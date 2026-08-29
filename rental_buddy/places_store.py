"""Offline nearby-amenity lookup for bus stops, rail stations, shops, and schools.

The Daytona sandbox has no outbound internet, so live Overpass and DataMall calls
cannot answer during the demo. These packaged snapshots can: each carries the
provider, source, and the time the snapshot itself was captured, so the interface
can show the data's vintage instead of implying a fresh check.

Distances are straight-line metres from the building coordinate. That is what a
point dataset supports, and it is labelled as such everywhere it surfaces — it is
never presented as walking time.

A dataset that is missing or unreadable returns ``unresolved`` for its own layer
and leaves the others alone. Nothing here invents a place.
"""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from .adapters import local_locations
from .config import PROJECT_ROOT

BUS_STOPS_CACHE = PROJECT_ROOT / "artifacts" / "enrichment" / "lta_bus_stops_cache.json"
RAIL_STATIONS_DB = PROJECT_ROOT / "artifacts" / "transit-locations" / "singapore_rail_stations.db"
GROCERY_DB = PROJECT_ROOT / "artifacts" / "grocery-locations" / "singapore_grocery_locations.db"
SCHOOLS_DB = PROJECT_ROOT / "artifacts" / "school-locations" / "singapore_schools.db"

DEFAULT_RADIUS_M = 1000
DEFAULT_LIMIT = 5


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(a))


def _bounding_box(latitude: float, longitude: float, radius_m: float) -> tuple[float, float, float, float]:
    """A cheap pre-filter so the fine distance test runs over few rows."""
    lat_delta = radius_m / 111_320.0
    lon_delta = radius_m / (111_320.0 * max(math.cos(math.radians(latitude)), 0.01))
    return (latitude - lat_delta, latitude + lat_delta, longitude - lon_delta, longitude + lon_delta)


@lru_cache(maxsize=1)
def _bus_stops() -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    if not BUS_STOPS_CACHE.exists():
        return None
    try:
        cache = json.loads(BUS_STOPS_CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    stops = cache.get("stops") or []
    if not stops:
        return None
    return stops, {
        "provider": cache.get("provider", "lta_datamall"),
        "source": cache.get("source", ""),
        "snapshot_captured_at": cache.get("fetched_at"),
        "dataset_rows": cache.get("count", len(stops)),
    }


@lru_cache(maxsize=8)
def _table_rows(database: Path, table: str, columns: tuple[str, ...]) -> tuple[tuple, ...] | None:
    if not database.exists():
        return None
    try:
        with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as connection:
            return tuple(connection.execute(f"SELECT {', '.join(columns)} FROM {table}"))
    except sqlite3.Error:
        return None


@lru_cache(maxsize=8)
def _snapshot_provenance(database: Path, dataset: str) -> dict[str, Any]:
    if not database.exists():
        return {}
    try:
        with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as connection:
            row = connection.execute(
                "SELECT provider, source, fetched_at, row_count FROM snapshot_provenance WHERE dataset = ?",
                (dataset,),
            ).fetchone()
    except sqlite3.Error:
        return {}
    if not row:
        return {}
    return {"provider": row[0], "source": row[1], "snapshot_captured_at": row[2], "dataset_rows": row[3]}


def _nearest(
    rows: list[dict[str, Any]],
    latitude: float,
    longitude: float,
    radius_m: float,
    limit: int,
) -> list[dict[str, Any]]:
    south, north, west, east = _bounding_box(latitude, longitude, radius_m)
    found = []
    for row in rows:
        lat, lon = row["latitude"], row["longitude"]
        if not (south <= lat <= north and west <= lon <= east):
            continue
        distance = _haversine_m(latitude, longitude, lat, lon)
        if distance <= radius_m:
            entry = {key: value for key, value in row.items() if key not in {"latitude", "longitude"}}
            entry.update({
                "latitude": lat,
                "longitude": lon,
                "straight_line_distance_m": round(distance),
            })
            found.append(entry)
    found.sort(key=lambda item: item["straight_line_distance_m"])
    return found[:limit]


def _layer(rows: list[dict[str, Any]] | None, provenance: dict[str, Any], **kwargs) -> dict[str, Any]:
    if rows is None:
        return {"status": "unresolved", "reason": "packaged snapshot unavailable", "items": []}
    return {"status": "verified", "items": _nearest(rows, **kwargs), **provenance}


def bus_stops_near(latitude: float, longitude: float, radius_m: float, limit: int) -> dict[str, Any]:
    loaded = _bus_stops()
    if loaded is None:
        return {"status": "unresolved", "reason": "packaged snapshot unavailable", "items": []}
    stops, provenance = loaded
    rows = [
        {"name": stop["name"], "bus_stop_code": stop["code"], "road": stop.get("road"),
         "latitude": stop["latitude"], "longitude": stop["longitude"]}
        for stop in stops
    ]
    return _layer(rows, provenance, latitude=latitude, longitude=longitude, radius_m=radius_m, limit=limit)


def rail_stations_near(latitude: float, longitude: float, radius_m: float, limit: int) -> dict[str, Any]:
    raw = _table_rows(RAIL_STATIONS_DB, "rail_stations", ("name", "kind", "latitude", "longitude"))
    rows = None if raw is None else [
        {"name": name, "kind": kind, "latitude": lat, "longitude": lon} for name, kind, lat, lon in raw
    ]
    return _layer(rows, _snapshot_provenance(RAIL_STATIONS_DB, "stations"),
                  latitude=latitude, longitude=longitude, radius_m=radius_m, limit=limit)


def shops_near(latitude: float, longitude: float, radius_m: float, limit: int) -> dict[str, Any]:
    raw = _table_rows(
        GROCERY_DB, "grocery_locations",
        ("name", "category", "brand", "latitude", "longitude"),
    )
    rows = None if raw is None else [
        {"name": name, "kind": category, "brand": brand, "latitude": lat, "longitude": lon}
        for name, category, brand, lat, lon in raw
        if lat is not None and lon is not None
    ]
    provenance = {
        "provider": "singapore_grocery_snapshot",
        "source": "artifacts/grocery-locations/singapore_grocery_locations.db",
        "snapshot_captured_at": None,
        "dataset_rows": len(rows) if rows else 0,
    }
    return _layer(rows, provenance, latitude=latitude, longitude=longitude, radius_m=radius_m, limit=limit)


def schools_near(latitude: float, longitude: float, radius_m: float, limit: int) -> dict[str, Any]:
    raw = _table_rows(SCHOOLS_DB, "schools", ("name", "kind", "latitude", "longitude"))
    rows = None if raw is None else [
        {"name": name, "kind": kind, "latitude": lat, "longitude": lon} for name, kind, lat, lon in raw
    ]
    return _layer(rows, _snapshot_provenance(SCHOOLS_DB, "schools"),
                  latitude=latitude, longitude=longitude, radius_m=radius_m, limit=limit)


LAYERS = {
    "bus_stops": bus_stops_near,
    "mrt_stations": rail_stations_near,
    "groceries": shops_near,
    "schools": schools_near,
}


def amenities_near(
    latitude: float,
    longitude: float,
    radius_m: float = DEFAULT_RADIUS_M,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Every offline amenity layer around one coordinate, in `candidate.nearby` shape."""
    nearby: dict[str, Any] = {
        "status": "verified",
        "provider": "packaged_snapshots",
        "source": "offline datasets packaged with this repository",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "distance_semantics": "straight_line_only_not_commute",
        "search_radius_m": radius_m,
        "layer_sources": {},
    }
    unresolved = []
    for key, lookup in LAYERS.items():
        layer = lookup(latitude, longitude, radius_m, limit)
        nearby[key] = layer.get("items", [])
        if layer["status"] != "verified":
            unresolved.append(key)
            nearby["layer_sources"][key] = {"status": "unresolved", "reason": layer.get("reason")}
            continue
        nearby["layer_sources"][key] = {
            "status": "verified",
            "provider": layer.get("provider"),
            "source": layer.get("source"),
            "snapshot_captured_at": layer.get("snapshot_captured_at"),
            "dataset_rows": layer.get("dataset_rows"),
        }
    if unresolved:
        nearby["partial_layers_unresolved"] = unresolved
    # The bus layer keeps its own provenance keys so the map legend can still
    # say the stops are LTA's rather than OpenStreetMap's.
    bus_source = nearby["layer_sources"].get("bus_stops") or {}
    if bus_source.get("status") == "verified":
        nearby["bus_stops_provider"] = bus_source.get("provider")
        nearby["bus_stops_source"] = bus_source.get("source")
        nearby["bus_stops_dataset_fetched_at"] = bus_source.get("snapshot_captured_at")
    return nearby


def amenities_for_project(
    normalized_project: str,
    radius_m: float = DEFAULT_RADIUS_M,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Resolve a project through the packaged address snapshot, then look around it."""
    project = str(normalized_project or "").strip().upper()
    if not project:
        raise ValueError("project is required")
    location = local_locations.lookup_project(project)
    if location.get("status") != "verified":
        return {
            "project": project,
            "location": {"status": "unresolved", "reason": location.get("reason"),
                         "provider": location.get("provider")},
            "nearby": {
                "status": "unresolved",
                "reason": "project_location_unresolved",
                "provider": "packaged_snapshots",
                "checked_at": datetime.now(timezone.utc).isoformat(),
            },
        }
    return {
        "project": project,
        "location": {
            "status": "verified",
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "street_address": ", ".join(filter(None, [
                str((location.get("payload") or {}).get("source_street") or "").strip(),
                "Singapore",
            ])),
            "provider": location.get("provider"),
            "source": location.get("source"),
            "checked_at": location.get("checked_at"),
        },
        "nearby": amenities_near(location["latitude"], location["longitude"], radius_m, limit),
    }
