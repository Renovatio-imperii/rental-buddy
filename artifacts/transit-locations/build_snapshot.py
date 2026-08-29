#!/usr/bin/env python3
"""Build the packaged MRT/LRT station and school snapshots from OpenStreetMap.

Run from a machine with internet; the Daytona sandbox has none, which is exactly
why these snapshots are packaged. Every row keeps its OSM id so a reviewer can
trace it back, and the run itself is stamped into a provenance table.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ENDPOINT = "https://overpass-api.de/api/interpreter"
ROOT = Path(__file__).resolve().parents[2]

DATASETS = {
    "stations": {
        "path": ROOT / "artifacts" / "transit-locations" / "singapore_rail_stations.db",
        "table": "rail_stations",
        "query": """
            [out:json][timeout:180];
            area["ISO3166-1"="SG"][admin_level=2]->.sg;
            (
              node(area.sg)["railway"="station"]["station"="subway"];
              way(area.sg)["railway"="station"]["station"="subway"];
              node(area.sg)["railway"="station"]["station"="light_rail"];
              node(area.sg)["station"="light_rail"];
            );
            out center tags;
        """,
        "kind": lambda tags: "LRT" if tags.get("station") == "light_rail" else "MRT",
    },
    "schools": {
        "path": ROOT / "artifacts" / "school-locations" / "singapore_schools.db",
        "table": "schools",
        "query": """
            [out:json][timeout:180];
            area["ISO3166-1"="SG"][admin_level=2]->.sg;
            (
              node(area.sg)["amenity"="school"];
              way(area.sg)["amenity"="school"];
            );
            out center tags;
        """,
        "kind": lambda tags: str(tags.get("isced:level") or tags.get("school:type") or "school"),
    },
}


def fetch(query: str) -> dict:
    request = urllib.request.Request(
        ENDPOINT,
        data=f"data={query}".encode("utf-8"),
        headers={"User-Agent": "RentalBuddy-Hackathon/0.1 (Daytona HackSprint)",
                 "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=240) as response:
        return json.loads(response.read().decode("utf-8"))


def build(name: str) -> int:
    spec = DATASETS[name]
    payload = fetch(spec["query"])
    rows = []
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        label = tags.get("name")
        latitude = element.get("lat") or (element.get("center") or {}).get("lat")
        longitude = element.get("lon") or (element.get("center") or {}).get("lon")
        if not label or latitude is None or longitude is None:
            continue  # An unnamed or unplaceable feature is dropped, never invented.
        rows.append((
            f"{element.get('type')}/{element.get('id')}",
            label,
            spec["kind"](tags),
            float(latitude),
            float(longitude),
            tags.get("ref") or tags.get("railway:ref"),
        ))

    # Same-name duplicates (a station mapped as several nodes) collapse to one.
    unique: dict[str, tuple] = {}
    for row in rows:
        unique.setdefault(f"{row[1]}|{row[2]}", row)
    rows = list(unique.values())

    spec["path"].parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(spec["path"]) as connection:
        connection.execute(f"DROP TABLE IF EXISTS {spec['table']}")
        connection.execute(f"""
            CREATE TABLE {spec['table']} (
                osm_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                ref TEXT
            )
        """)
        connection.executemany(
            f"INSERT OR REPLACE INTO {spec['table']} VALUES (?,?,?,?,?,?)", rows)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS snapshot_provenance (
                dataset TEXT, provider TEXT, source TEXT, fetched_at TEXT, row_count INTEGER
            )
        """)
        connection.execute("DELETE FROM snapshot_provenance WHERE dataset = ?", (name,))
        connection.execute(
            "INSERT INTO snapshot_provenance VALUES (?,?,?,?,?)",
            (name, "openstreetmap_overpass", ENDPOINT,
             datetime.now(timezone.utc).isoformat(), len(rows)),
        )
    return len(rows)


if __name__ == "__main__":
    for dataset in sys.argv[1:] or list(DATASETS):
        print(f"{dataset}: {build(dataset)} rows -> {DATASETS[dataset]['path']}")
