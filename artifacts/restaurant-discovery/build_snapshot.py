#!/usr/bin/env python3
"""Build the countrywide OSM food-place fallback used by the demo server."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SOURCE_ENDPOINT = "https://overpass-api.de/api/interpreter"
SOURCE_QUERY = (
    '[out:json][timeout:180];area["ISO3166-1"="SG"][admin_level=2]->.sg;'
    'nwr(area.sg)[amenity~"^(restaurant|cafe|fast_food|food_court)$"][name];'
    "out center tags;"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_json", type=Path, help="Overpass JSON produced by SOURCE_QUERY")
    parser.add_argument(
        "--output", type=Path,
        default=Path(__file__).with_name("singapore_food_places.db"),
    )
    args = parser.parse_args()
    payload = json.loads(args.input_json.read_text(encoding="utf-8"))
    rows = []
    for element in payload.get("elements") or []:
        tags = element.get("tags") or {}
        name = str(tags.get("name") or "").strip()
        latitude = element.get("lat") or (element.get("center") or {}).get("lat")
        longitude = element.get("lon") or (element.get("center") or {}).get("lon")
        if not name or latitude is None or longitude is None:
            continue
        provider_id = f"{element.get('type')}/{element.get('id')}"
        cuisines = [part.strip() for part in str(tags.get("cuisine") or "").split(";") if part.strip()]
        categories = [str(tags.get("amenity") or "restaurant").replace("_", " "), *cuisines]
        address = " ".join(str(value).strip() for value in (
            tags.get("addr:housenumber"), tags.get("addr:street"),
        ) if value) or None
        rows.append((
            provider_id, name, float(latitude), float(longitude),
            json.dumps(categories, ensure_ascii=False), address,
            tags.get("website") or tags.get("contact:website"),
            f"https://www.openstreetmap.org/{provider_id}",
        ))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.unlink(missing_ok=True)
    built_at = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(args.output) as connection:
        connection.execute(
            "CREATE TABLE food_places ("
            " provider_place_id TEXT PRIMARY KEY, name TEXT NOT NULL,"
            " latitude REAL NOT NULL, longitude REAL NOT NULL, categories_json TEXT NOT NULL,"
            " address TEXT, website TEXT, source_url TEXT NOT NULL)"
        )
        connection.execute("CREATE INDEX food_places_lat_lon ON food_places(latitude, longitude)")
        connection.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.executemany(
            "INSERT OR REPLACE INTO food_places VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows,
        )
        connection.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("built_at", built_at),
            ("source_endpoint", SOURCE_ENDPOINT),
            ("source_query", SOURCE_QUERY),
            ("attribution", "© OpenStreetMap contributors"),
            ("license", "Open Database License (ODbL)"),
            ("row_count", str(len(rows))),
        ])
    print(f"Wrote {len(rows)} places to {args.output}")


if __name__ == "__main__":
    main()
