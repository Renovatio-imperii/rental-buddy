"""Fast local join against a bulk OneMap-derived Singapore address snapshot."""

from __future__ import annotations

import argparse
import csv
import gzip
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .onemap_buildings import (
    Candidate,
    GENERIC_PROJECTS,
    ProjectRecord,
    choose_candidates,
    initialize_output,
    load_projects,
    normalize,
    save_resolution,
)


PROVIDER = "OneMap-derived bulk address snapshot (2020-06-10)"


def load_address_indexes(path: Path) -> tuple[dict[str, list[Candidate]], dict[str, list[Candidate]]]:
    by_building: dict[str, list[Candidate]] = defaultdict(list)
    by_road: dict[str, list[Candidate]] = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                latitude = float(row["LATITUDE"])
                longitude = float(row["LONGITUDE"])
            except (KeyError, TypeError, ValueError):
                continue
            postal = str(row.get("POSTAL") or "").strip().zfill(6)
            if not postal.isdigit() or len(postal) != 6:
                postal = ""
            building = str(row.get("BUILDING") or "").strip()
            road = str(row.get("ROAD_NAME") or "").strip()
            candidate = Candidate(
                search_value=building if building and normalize(building) != "NIL" else str(row.get("ADDRESS") or "").strip(),
                block_number=str(row.get("BLK_NO") or "").strip(),
                road_name=road,
                building="" if normalize(building) == "NIL" else building,
                address=str(row.get("ADDRESS") or "").strip(),
                postal_code=postal,
                latitude=latitude,
                longitude=longitude,
            )
            if candidate.building:
                by_building[normalize(candidate.building)].append(candidate)
            if road:
                by_road[normalize(road)].append(candidate)
    return dict(by_building), dict(by_road)


def candidates_for(
    project: ProjectRecord,
    by_building: dict[str, list[Candidate]],
    by_road: dict[str, list[Candidate]],
) -> list[Candidate]:
    project_key = normalize(project.project)
    exact = by_building.get(project_key, [])
    if exact:
        return exact
    road_candidates = by_road.get(normalize(project.street), [])
    if not road_candidates:
        return []
    return [
        candidate
        for candidate in road_candidates
        if project_key in normalize(candidate.building)
        or project_key in normalize(candidate.search_value)
        or (
            candidate.block_number
            and project_key.startswith(normalize(candidate.block_number) + " ")
        )
    ]


def run(args: argparse.Namespace) -> int:
    by_building, by_road = load_address_indexes(args.addresses)
    projects = load_projects(args.source_db)
    connection = initialize_output(args.output_db)
    checked_at = datetime.now(timezone.utc).isoformat()
    verified = unresolved = 0
    try:
        for index, project in enumerate(projects, start=1):
            query = " ".join(part for part in (project.project, project.street, "Singapore") if part)
            if normalize(project.project) in GENERIC_PROJECTS:
                status, accepted, reason = "unresolved", [], "generic_project_name"
            else:
                status, accepted, reason = choose_candidates(project, candidates_for(project, by_building, by_road))
            save_resolution(
                connection,
                project,
                query,
                status,
                accepted,
                reason + ";bulk_snapshot_requires_freshness_review",
                checked_at,
                provider=PROVIDER,
            )
            verified += status == "verified"
            unresolved += status != "verified"
            if index % args.progress_every == 0 or index == len(projects):
                print(f"processed={index} verified={verified} unresolved={unresolved} total={len(projects)}", flush=True)
    finally:
        connection.close()
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Join Rental Buddy projects to a bulk Singapore address snapshot")
    parser.add_argument("--source-db", type=Path, default=Path("data/runtime/rental_intelligence.db"))
    parser.add_argument("--addresses", type=Path, required=True)
    parser.add_argument("--output-db", type=Path, default=Path("artifacts/address-enrichment/building_locations_bulk.db"))
    parser.add_argument("--progress-every", type=int, default=500)
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
