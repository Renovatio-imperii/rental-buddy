"""Project locations from the packaged OneMap-derived address snapshot.

participant-1 resolved every rental project against OneMap and stored the result
in ``artifacts/address-enrichment/building_locations_final.db``. Reading it needs
no network, so the map can be filled inside the Daytona sandbox, which has no
outbound internet.

This is a lookup, not a guess: a project the snapshot could not resolve is
returned as ``unresolved`` here too, carrying the snapshot's own reason. The
snapshot's provider string and resolution reason are propagated so the interface
can show the data's vintage rather than implying a fresh check.
"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT, env_path
from .base import unresolved, verified

DEFAULT_LOCATIONS_DB = (
    PROJECT_ROOT / "artifacts" / "address-enrichment" / "building_locations_final.db"
)
PROVIDER = "onemap_project_snapshot"
_TABLE = "project_location_groups"


def locations_db_path() -> Path:
    return env_path("RENTAL_BUDDY_LOCATIONS_DB", DEFAULT_LOCATIONS_DB)


def lookup_project(normalized_project: str, path: Path | None = None) -> dict[str, Any]:
    """Resolve a normalized project name to a centroid from the packaged snapshot."""
    key = str(normalized_project or "").strip().upper()
    if not key:
        return unresolved(PROVIDER, "empty_project")

    database = path or locations_db_path()
    if not database.exists():
        return unresolved(PROVIDER, "snapshot_unavailable", query=key)

    try:
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    except sqlite3.Error:
        return unresolved(PROVIDER, "snapshot_unreadable", query=key)
    try:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"SELECT status, centroid_latitude, centroid_longitude, address_count,"
            f" provider, checked_at, resolution_reason, source_street"
            f" FROM {_TABLE} WHERE normalized_project = ?",
            (key,),
        ).fetchall()
    except sqlite3.Error:
        return unresolved(PROVIDER, "snapshot_query_failed", query=key)
    finally:
        connection.close()

    if not rows:
        return unresolved(PROVIDER, "not_in_snapshot", query=key)

    usable = [
        row for row in rows
        if row["status"] == "verified"
        and isinstance(row["centroid_latitude"], (int, float))
        and isinstance(row["centroid_longitude"], (int, float))
    ]
    if not usable:
        return unresolved(
            rows[0]["provider"] or PROVIDER,
            rows[0]["resolution_reason"] or "unresolved_in_snapshot",
            query=key,
        )

    # A development split across streets keeps one group per street; the group
    # with the most matched blocks is the best single marker for the project.
    best = max(usable, key=lambda row: row["address_count"] or 0)
    return verified(
        best["provider"] or PROVIDER,
        f"{database.name}#{_TABLE}",
        {
            "matched_project": key,
            "source_street": best["source_street"],
            "address_count": best["address_count"],
            "resolution_reason": best["resolution_reason"],
        },
        latitude=float(best["centroid_latitude"]),
        longitude=float(best["centroid_longitude"]),
        query=key,
        # When the snapshot resolved this project, not when we read it back.
        checked_at=best["checked_at"],
    )


# --- area lookup ---------------------------------------------------------------
#
# "Somewhere around Tampines" needs a point to measure from. The packaged address
# snapshot already holds 10,846 geocoded Singapore addresses, so an area centre is
# derived from the addresses whose road or building name carries that word. This
# needs no network, which matters because the sandbox has no route to a geocoder.
#
# An area we cannot resolve is reported unresolved; it is never guessed at, and a
# search is never silently run against the wrong part of the island.

_AREA_TABLE = "building_addresses"
MIN_AREA_MATCHES = 3


def area_centre(name: str, path: Path | None = None) -> dict[str, Any]:
    """Resolve an area name to a centre point from the packaged address snapshot."""
    text = " ".join(str(name or "").split()).strip()
    if len(text) < 3:
        return unresolved(PROVIDER, "area_name_too_short", query=text)

    database = path or locations_db_path()
    if not database.exists():
        return unresolved(PROVIDER, "snapshot_unavailable", query=text)

    like = f"%{text.upper()}%"
    try:
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    except sqlite3.Error:
        return unresolved(PROVIDER, "snapshot_unreadable", query=text)
    try:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            f"SELECT COUNT(*) AS matches, AVG(latitude) AS lat, AVG(longitude) AS lon"
            f" FROM {_AREA_TABLE}"
            f" WHERE UPPER(road_name) LIKE ? OR UPPER(building) LIKE ?",
            (like, like),
        ).fetchone()
    except sqlite3.Error:
        return unresolved(PROVIDER, "snapshot_query_failed", query=text)
    finally:
        connection.close()

    matches = int(row["matches"] or 0)
    if matches < MIN_AREA_MATCHES:
        # One or two hits is a coincidence in a street name, not an area.
        return unresolved(PROVIDER, "area_not_in_snapshot", query=text, matches=matches)
    if row["lat"] is None or row["lon"] is None:
        return unresolved(PROVIDER, "area_without_coordinates", query=text)

    return verified(
        PROVIDER,
        f"{database.name}#{_AREA_TABLE}",
        {"area": text, "address_matches": matches,
         "method": "mean position of snapshot addresses whose road or building name contains the area"},
        latitude=float(row["lat"]),
        longitude=float(row["lon"]),
        query=text,
    )


def projects_within(latitude: float, longitude: float, radius_km: float,
                    path: Path | None = None) -> set[str] | None:
    """Normalized project names whose snapshot centroid lies within the radius.

    One query over the 2,491 project centroids, so an area can be applied before
    ranking instead of filtering a handful of already-ranked rows. Returns None
    when the snapshot is unavailable, which the caller must treat as "cannot
    filter" rather than "nothing matched".
    """
    database = path or locations_db_path()
    if not database.exists():
        return None
    # A degree of latitude is ~111 km; longitude shrinks with the cosine. A
    # bounding box first keeps the exact test off most rows.
    lat_pad = radius_km / 111.0
    lon_pad = radius_km / max(1e-6, 111.0 * math.cos(math.radians(latitude)))
    try:
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        rows = connection.execute(
            f"SELECT normalized_project, centroid_latitude, centroid_longitude"
            f" FROM {_TABLE}"
            f" WHERE status = 'verified'"
            f"   AND centroid_latitude BETWEEN ? AND ?"
            f"   AND centroid_longitude BETWEEN ? AND ?",
            (latitude - lat_pad, latitude + lat_pad, longitude - lon_pad, longitude + lon_pad),
        ).fetchall()
    except sqlite3.Error:
        return None
    finally:
        connection.close()

    near: set[str] = set()
    for name, lat, lon in rows:
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            continue
        if _km_between(latitude, longitude, float(lat), float(lon)) <= radius_km:
            near.add(str(name))
    return near


def _km_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(a))
