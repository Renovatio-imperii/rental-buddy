"""Nearby gyms and studios from the packaged Singapore fitness dataset."""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .adapters import local_locations
from .config import PROJECT_ROOT

DATABASE = PROJECT_ROOT / "artifacts/fitness-locations/singapore_fitness_locations.db"
PROVIDER = "singapore_fitness_locations"


def fitness_for_project(project: str, radius_m: int = 3000, limit: int = 30) -> dict:
    project = str(project or "").strip().upper()
    location = local_locations.lookup_project(project)
    if location.get("status") != "verified":
        return _response(project, location, _unresolved("project_location_unresolved"))
    if not DATABASE.exists():
        return _response(project, location, _unresolved("fitness_snapshot_unavailable"))

    radius_m = max(100, min(int(radius_m), 10000))
    limit = max(1, min(int(limit), 50))
    latitude, longitude = float(location["latitude"]), float(location["longitude"])
    lat_delta = radius_m / 111_320
    lon_delta = radius_m / (111_320 * max(math.cos(math.radians(latitude)), 0.01))
    try:
        with sqlite3.connect(f"file:{DATABASE}?mode=ro", uri=True) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT location_id,name,brand,category,full_address,postal_code,latitude,longitude,"
                "source,source_url,verified_at,operational_status FROM fitness_locations "
                "WHERE name NOT LIKE 'Unnamed%' AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (latitude-lat_delta, latitude+lat_delta, longitude-lon_delta, longitude+lon_delta),
            ).fetchall()
    except sqlite3.Error:
        return _response(project, location, _unresolved("fitness_snapshot_unreadable"))

    items = []
    for row in rows:
        distance = _haversine(latitude, longitude, row["latitude"], row["longitude"])
        if distance <= radius_m:
            items.append({
                "location_id": row["location_id"], "name": row["name"], "brand": row["brand"],
                "category": row["category"], "address": row["full_address"],
                "postal_code": row["postal_code"], "latitude": row["latitude"],
                "longitude": row["longitude"], "straight_line_distance_m": round(distance),
                "source": row["source"], "source_url": row["source_url"],
                "verified_at": row["verified_at"], "operational_status": row["operational_status"],
            })
    items.sort(key=lambda item: (item["straight_line_distance_m"], item["name"]))
    return _response(project, location, {
        "status": "verified", "provider": PROVIDER,
        "checked_at": datetime.now(timezone.utc).isoformat(), "search_radius_m": radius_m,
        "ranking_semantics": "nearest_only_not_quality",
        "distance_semantics": "straight_line_only_not_travel_time", "items": items[:limit],
    })


def _response(project: str, location: dict, fitness: dict) -> dict:
    return {"project": project, "location": location, "fitness": fitness}


def _unresolved(reason: str) -> dict:
    return {"status": "unresolved", "provider": PROVIDER, "reason": reason,
            "checked_at": datetime.now(timezone.utc).isoformat(), "items": []}


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2-lat1), math.radians(lon2-lon1)
    value = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 6_371_000 * 2 * math.atan2(math.sqrt(value), math.sqrt(1-value))
