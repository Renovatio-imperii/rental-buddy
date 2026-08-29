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
