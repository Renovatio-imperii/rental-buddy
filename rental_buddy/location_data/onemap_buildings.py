"""Resolve Rental Buddy projects to source-attributed OneMap addresses.

This module deliberately writes to a separate enrichment database. It never
modifies the packaged rental evidence databases and never guesses a location
when the source candidates are ambiguous.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


ONEMAP_SEARCH_URL = "https://www.onemap.gov.sg/api/common/elastic/search"
SINGAPORE_BOUNDS = (1.13, 1.48, 103.59, 104.10)
GENERIC_PROJECTS = {"RESIDENTIAL APARTMENTS", "APARTMENTS", "CONDOMINIUMS"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize(value: object) -> str:
    text = str(value or "").upper().replace("@", " AT ")
    return " ".join(re.findall(r"[A-Z0-9]+", text))


@dataclass(frozen=True)
class ProjectRecord:
    project: str
    normalized_project: str
    street: str
    district: str


@dataclass(frozen=True)
class Candidate:
    search_value: str
    block_number: str
    road_name: str
    building: str
    address: str
    postal_code: str
    latitude: float
    longitude: float
    score: int = 0

    @classmethod
    def from_onemap(cls, row: dict) -> "Candidate | None":
        try:
            latitude = float(row.get("LATITUDE"))
            longitude = float(row.get("LONGITUDE") or row.get("LONGTITUDE"))
        except (TypeError, ValueError):
            return None
        min_lat, max_lat, min_lon, max_lon = SINGAPORE_BOUNDS
        if not (min_lat <= latitude <= max_lat and min_lon <= longitude <= max_lon):
            return None
        postal = str(row.get("POSTAL") or "").strip()
        return cls(
            search_value=str(row.get("SEARCHVAL") or "").strip(),
            block_number=str(row.get("BLK_NO") or "").strip(),
            road_name=str(row.get("ROAD_NAME") or "").strip(),
            building=str(row.get("BUILDING") or "").strip(),
            address=str(row.get("ADDRESS") or "").strip(),
            postal_code=postal if re.fullmatch(r"\d{6}", postal) else "",
            latitude=latitude,
            longitude=longitude,
        )


def _score(project: ProjectRecord, candidate: Candidate) -> int:
    project_name = normalize(project.project)
    building = normalize(candidate.building)
    search_value = normalize(candidate.search_value)
    expected_road = normalize(project.street)
    road = normalize(candidate.road_name)
    score = 0
    if building == project_name:
        score += 70
    elif project_name and project_name in building:
        score += 55
    elif project_name and project_name in search_value:
        score += 45
    if expected_road and road == expected_road:
        score += 25
    elif expected_road and (expected_road in road or road in expected_road):
        score += 15
    project_leading_number = re.match(r"^#?\s*(\d+[A-Z]?)\b", project.project.strip(), re.I)
    if project_leading_number and normalize(candidate.block_number) == normalize(project_leading_number.group(1)):
        score += 10
    if candidate.postal_code:
        score += 5
    return score


def choose_candidates(project: ProjectRecord, candidates: Iterable[Candidate]) -> tuple[str, list[Candidate], str]:
    """Return status, accepted addresses, and a transparent resolution reason."""
    if normalize(project.project) in GENERIC_PROJECTS:
        return "unresolved", [], "generic_project_name"
    scored = [Candidate(**{**candidate.__dict__, "score": _score(project, candidate)}) for candidate in candidates]
    scored.sort(key=lambda item: (-item.score, item.postal_code, item.address))
    if not scored:
        return "unresolved", [], "no_candidates"
    best = scored[0].score
    if best < 70:
        return "unresolved", [], f"low_match_score:{best}"
    accepted = [item for item in scored if item.score >= max(70, best - 10)]
    exact_buildings = [item for item in accepted if normalize(item.building) == normalize(project.project)]
    if exact_buildings:
        accepted = exact_buildings
    unique: dict[tuple[str, str, float, float], Candidate] = {}
    for item in accepted:
        unique[(item.address, item.postal_code, item.latitude, item.longitude)] = item
    result = list(unique.values())
    if not result:
        return "unresolved", [], "no_accepted_candidates"
    return "verified", result, "exact_or_high_confidence_project_and_street_match"


def load_projects(source_db: Path) -> list[ProjectRecord]:
    connection = sqlite3.connect(f"file:{source_db}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            """
            SELECT project, normalized_project, street, district
            FROM project_unit_archetypes
            GROUP BY normalized_project, street, district
            ORDER BY normalized_project, street
            """
        ).fetchall()
    finally:
        connection.close()
    return [ProjectRecord(*(str(value or "") for value in row)) for row in rows]


def search_onemap(query: str, token: str | None, timeout: int = 30, retries: int = 4) -> tuple[list[Candidate], dict]:
    params = urllib.parse.urlencode({
        "searchVal": query,
        "returnGeom": "Y",
        "getAddrDetails": "Y",
        "pageNum": 1,
    })
    request = urllib.request.Request(f"{ONEMAP_SEARCH_URL}?{params}")
    request.add_header("User-Agent", "RentalBuddyAddressEnrichment/1.0")
    if token:
        request.add_header("Authorization", token)
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt >= retries:
                raise
            time.sleep(min(8.0, 0.75 * (2 ** attempt)))
    else:  # pragma: no cover - loop either returns data or raises.
        raise last_error or RuntimeError("OneMap request failed")
    candidates = [candidate for row in payload.get("results", []) if (candidate := Candidate.from_onemap(row))]
    return candidates, payload


def initialize_output(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS project_location_groups (
            normalized_project TEXT NOT NULL,
            project TEXT NOT NULL,
            source_street TEXT,
            district TEXT,
            status TEXT NOT NULL,
            resolution_reason TEXT NOT NULL,
            address_count INTEGER NOT NULL DEFAULT 0,
            centroid_latitude REAL,
            centroid_longitude REAL,
            provider TEXT NOT NULL,
            checked_at TEXT NOT NULL,
            query TEXT NOT NULL,
            PRIMARY KEY (normalized_project, source_street)
        );
        CREATE TABLE IF NOT EXISTS building_addresses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            normalized_project TEXT NOT NULL,
            project TEXT NOT NULL,
            source_street TEXT,
            search_value TEXT,
            block_number TEXT,
            road_name TEXT,
            building TEXT,
            full_address TEXT NOT NULL,
            postal_code TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            match_score INTEGER NOT NULL,
            provider TEXT NOT NULL,
            checked_at TEXT NOT NULL,
            UNIQUE (normalized_project, source_street, full_address, latitude, longitude)
        );
        CREATE INDEX IF NOT EXISTS idx_building_addresses_project
            ON building_addresses(normalized_project);
        CREATE INDEX IF NOT EXISTS idx_building_addresses_postal
            ON building_addresses(postal_code);
        """
    )
    return connection


def already_checked(connection: sqlite3.Connection, project: ProjectRecord, retry_unresolved: bool = False) -> bool:
    row = connection.execute(
        "SELECT status, resolution_reason FROM project_location_groups WHERE normalized_project=? AND source_street=?",
        (project.normalized_project, project.street),
    ).fetchone()
    if row is None or row[0] == "error":
        return False
    if row[0] == "verified":
        return True
    if "generic_project_name" in str(row[1]):
        return True
    return not retry_unresolved


def save_resolution(
    connection: sqlite3.Connection,
    project: ProjectRecord,
    query: str,
    status: str,
    accepted: list[Candidate],
    reason: str,
    checked_at: str,
    provider: str = "OneMap Search API",
) -> None:
    centroid_latitude = sum(item.latitude for item in accepted) / len(accepted) if accepted else None
    centroid_longitude = sum(item.longitude for item in accepted) / len(accepted) if accepted else None
    connection.execute(
        """
        INSERT OR REPLACE INTO project_location_groups
        (normalized_project, project, source_street, district, status, resolution_reason,
         address_count, centroid_latitude, centroid_longitude, provider, checked_at, query)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            project.normalized_project, project.project, project.street, project.district,
            status, reason, len(accepted), centroid_latitude, centroid_longitude, provider, checked_at, query,
        ),
    )
    connection.execute(
        "DELETE FROM building_addresses WHERE normalized_project=? AND source_street=?",
        (project.normalized_project, project.street),
    )
    connection.executemany(
        """
        INSERT OR IGNORE INTO building_addresses
        (normalized_project, project, source_street, search_value, block_number, road_name,
         building, full_address, postal_code, latitude, longitude, match_score, provider, checked_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                project.normalized_project, project.project, project.street, item.search_value,
                item.block_number, item.road_name, item.building, item.address, item.postal_code,
                item.latitude, item.longitude, item.score, provider, checked_at,
            )
            for item in accepted
        ],
    )
    connection.commit()


def run(args: argparse.Namespace) -> int:
    projects = load_projects(args.source_db)
    if args.limit:
        projects = projects[: args.limit]
    token = os.environ.get(args.token_env) if args.token_env else None
    connection = initialize_output(args.output_db)
    pending = [
        project
        for project in projects
        if not (args.resume and already_checked(connection, project, args.retry_unresolved))
    ]
    processed = verified = unresolved = failed = 0

    def resolve(item: tuple[int, ProjectRecord]) -> tuple[ProjectRecord, str, str, list[Candidate], str, str]:
        index, project = item
        if args.delay:
            time.sleep((index % max(args.workers, 1)) * args.delay)
        query = " ".join(part for part in (project.project, project.street, "Singapore") if part)
        checked_at = now_iso()
        if normalize(project.project) in GENERIC_PROJECTS:
            return project, query, "unresolved", [], "generic_project_name", checked_at
        try:
            candidates, payload = search_onemap(query, token, retries=args.retries)
            status, accepted, reason = choose_candidates(project, candidates)
            if payload.get("error") and not token:
                reason += ";token_missing_response_returned"
            return project, query, status, accepted, reason, checked_at
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            return project, query, "error", [], f"request_error:{type(exc).__name__}:{exc}", checked_at

    try:
        with ThreadPoolExecutor(max_workers=max(args.workers, 1)) as executor:
            results = executor.map(resolve, enumerate(pending, start=1))
            for project, query, status, accepted, reason, checked_at in results:
                save_resolution(connection, project, query, status, accepted, reason, checked_at)
                verified += status == "verified"
                unresolved += status == "unresolved"
                failed += status == "error"
                processed += 1
                if processed % args.progress_every == 0 or processed == len(pending):
                    print(f"processed={processed} verified={verified} unresolved={unresolved} errors={failed} total={len(pending)}", flush=True)
    finally:
        connection.close()
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Resolve Rental Buddy projects to OneMap addresses")
    parser.add_argument("--source-db", type=Path, default=Path("data/runtime/rental_intelligence.db"))
    parser.add_argument("--output-db", type=Path, default=Path("artifacts/address-enrichment/building_locations.db"))
    parser.add_argument("--token-env", default="ONEMAP_API_TOKEN")
    parser.add_argument("--delay", type=float, default=0.2)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--retries", type=int, default=4)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--progress-every", type=int, default=50)
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--retry-unresolved", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
