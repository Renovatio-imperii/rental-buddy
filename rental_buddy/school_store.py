"""Nearby education locations from the verified, packaged Singapore dataset."""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .adapters import local_locations
from .config import PROJECT_ROOT, school_locations_path

PROVIDER = "singapore_education_locations"
SOURCE = "artifacts/school-education-locations/school_locations.db"


def schools_for_project(
    normalized_project: str,
    radius_m: int = 3000,
    limit: int = 30,
    *,
    database_path: Path | None = None,
    locate: Callable[[str], dict[str, Any]] = local_locations.lookup_project,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Resolve a rental project and return the nearest verified schools.

    The result is a spatial lookup over a committed snapshot. Distance is
    straight-line proximity only; it is neither travel time nor a quality,
    admission, or catchment ranking.
    """
    project = str(normalized_project or "").strip().upper()
    location = locate(project)
    if location.get("status") != "verified":
        return _response(
            project,
            location,
            _unresolved("project_location_unresolved", now),
        )

    radius_m = max(100, min(int(radius_m), 10000))
    limit = max(1, min(int(limit), 50))
    latitude = float(location["latitude"])
    longitude = float(location["longitude"])
    database = database_path or school_locations_path()
    if not database.exists():
        return _response(project, location, _unresolved("school_snapshot_unavailable", now))

    # A small bounding box avoids calculating the distance to every row. The
    # final Haversine filter below is authoritative for the requested radius.
    latitude_delta = radius_m / 111_320
    longitude_delta = radius_m / (111_320 * max(math.cos(math.radians(latitude)), 0.01))
    try:
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT location_id, institution_name, institution_category, education_level,"
                " address, postal_code, latitude, longitude, coordinate_provider,"
                " address_source_url, coordinate_source_url, checked_at"
                " FROM school_locations"
                " WHERE location_status = 'verified'"
                " AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (
                    latitude - latitude_delta,
                    latitude + latitude_delta,
                    longitude - longitude_delta,
                    longitude + longitude_delta,
                ),
            ).fetchall()
            dataset_rows, dataset_checked_at = connection.execute(
                "SELECT COUNT(*), MAX(checked_at) FROM school_locations"
                " WHERE location_status = 'verified'"
            ).fetchone()
    except sqlite3.Error:
        return _response(project, location, _unresolved("school_snapshot_unreadable", now))

    items = []
    for row in rows:
        distance = _haversine_m(latitude, longitude, row["latitude"], row["longitude"])
        if distance > radius_m:
            continue
        items.append({
            "location_id": row["location_id"],
            "name": row["institution_name"],
            "category": row["institution_category"],
            "kind": row["education_level"],
            "address": row["address"],
            "postal_code": row["postal_code"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "straight_line_distance_m": round(distance),
            "coordinate_provider": row["coordinate_provider"],
            "address_source_url": row["address_source_url"],
            "coordinate_source_url": row["coordinate_source_url"],
            "checked_at": row["checked_at"],
        })
    items.sort(key=lambda item: (item["straight_line_distance_m"], item["name"]))

    schools = {
        "status": "verified",
        "provider": PROVIDER,
        "source": SOURCE if database.resolve() == (PROJECT_ROOT / SOURCE).resolve() else str(database),
        "checked_at": _iso(now),
        "dataset_checked_at": dataset_checked_at,
        "dataset_rows": dataset_rows,
        "search_radius_m": radius_m,
        "ranking_semantics": "nearest_only_not_quality",
        "distance_semantics": "straight_line_only_not_travel_time",
        "operational_status": "not_checked",
        "items": items[:limit],
    }
    return _response(project, location, schools)


def _response(project: str, location: dict[str, Any], schools: dict[str, Any]) -> dict[str, Any]:
    return {"project": project, "location": _public_location(location), "schools": schools}


def _unresolved(reason: str, now: datetime | None) -> dict[str, Any]:
    return {
        "status": "unresolved",
        "provider": PROVIDER,
        "reason": reason,
        "checked_at": _iso(now),
        "items": [],
    }


def _public_location(location: dict[str, Any]) -> dict[str, Any]:
    keys = ("status", "provider", "source", "reason", "checked_at", "latitude", "longitude")
    return {key: location[key] for key in keys if key in location}


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    value = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 6_371_000 * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def _iso(value: datetime | None = None) -> str:
    return (value or datetime.now(timezone.utc)).isoformat()
