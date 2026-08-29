"""Project-coordinate restaurant discovery with a bounded SQLite response cache."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .adapters import local_locations, restaurants
from .config import restaurant_cache_path

DEFAULT_TTL_SECONDS = 86400
MAX_TTL_SECONDS = 30 * 86400


def discover_for_project(
    normalized_project: str,
    radius_m: int = 1500,
    limit: int = 30,
    *,
    cache_path: Path | None = None,
    locate: Callable[[str], dict[str, Any]] = local_locations.lookup_project,
    fetch: Callable[[float, float, int, int], dict[str, Any]] = restaurants.nearby_restaurants,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Resolve one project through the address DB and retrieve nearby restaurants."""
    project = str(normalized_project or "").strip().upper()
    location = locate(project)
    if location.get("status") != "verified":
        return {
            "project": project,
            "location": _public_location(location),
            "restaurants": {
                "status": "unresolved",
                "provider": "restaurant_discovery",
                "reason": "project_location_unresolved",
                "checked_at": _iso(now),
                "items": [],
            },
        }

    radius_m = max(100, min(int(radius_m), 5000))
    limit = max(1, min(int(limit), 30))
    provider = restaurants.preferred_provider()
    moment = now or datetime.now(timezone.utc)
    path = cache_path or restaurant_cache_path()
    key = _cache_key(project, location["latitude"], location["longitude"], radius_m, limit, provider)
    cached = _read_cache(path, key)
    if cached and cached["expires_at"] > moment:
        result = dict(cached["result"])
        result["cache_state"] = "fresh"
        return {"project": project, "location": _public_location(location), "restaurants": result}

    result = fetch(float(location["latitude"]), float(location["longitude"]), radius_m, limit)
    result = _public_result(result)
    if result.get("status") == "verified":
        ttl = _ttl_seconds()
        _write_cache(path, key, project, provider, result, moment + timedelta(seconds=ttl))
        result["cache_state"] = "refreshed"
    elif cached:
        stale = dict(cached["result"])
        stale["cache_state"] = "stale"
        stale["refresh_error"] = result.get("reason", "provider_failed")
        result = stale
    else:
        result["cache_state"] = "miss"
    return {"project": project, "location": _public_location(location), "restaurants": result}


def _cache_key(project: str, lat: float, lon: float, radius_m: int, limit: int, provider: str) -> str:
    raw = f"{project}|{lat:.6f}|{lon:.6f}|{radius_m}|{limit}|{provider}".encode()
    return hashlib.sha256(raw).hexdigest()


def _connection(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS restaurant_cache ("
        " cache_key TEXT PRIMARY KEY, project TEXT NOT NULL, provider TEXT NOT NULL,"
        " result_json TEXT NOT NULL, expires_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    return connection


def _read_cache(path: Path, key: str) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        with sqlite3.connect(path) as connection:
            row = connection.execute(
                "SELECT result_json, expires_at FROM restaurant_cache WHERE cache_key = ?", (key,)
            ).fetchone()
        if not row:
            return None
        return {"result": json.loads(row[0]), "expires_at": datetime.fromisoformat(row[1])}
    except (sqlite3.Error, json.JSONDecodeError, ValueError):
        return None


def _write_cache(
    path: Path,
    key: str,
    project: str,
    provider: str,
    result: dict[str, Any],
    expires_at: datetime,
) -> None:
    try:
        with _connection(path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO restaurant_cache"
                " (cache_key, project, provider, result_json, expires_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (key, project, provider, json.dumps(result, ensure_ascii=False),
                 expires_at.isoformat(), datetime.now(timezone.utc).isoformat()),
            )
    except sqlite3.Error:
        # A cache failure must not turn a verified provider response into a failure.
        return


def _public_location(location: dict[str, Any]) -> dict[str, Any]:
    keys = ("status", "provider", "source", "reason", "checked_at", "latitude", "longitude")
    return {key: location[key] for key in keys if key in location}


def _public_result(result: dict[str, Any]) -> dict[str, Any]:
    public = {key: value for key, value in result.items() if key != "payload"}
    public["items"] = list(result.get("payload") or result.get("items") or [])
    return public


def _ttl_seconds() -> int:
    try:
        value = int(os.getenv("RENTAL_BUDDY_RESTAURANT_CACHE_TTL_SECONDS", DEFAULT_TTL_SECONDS))
    except ValueError:
        value = DEFAULT_TTL_SECONDS
    return max(60, min(value, MAX_TTL_SECONDS))


def _iso(value: datetime | None = None) -> str:
    return (value or datetime.now(timezone.utc)).isoformat()
