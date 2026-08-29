"""LTA DataMall adapter: authoritative Singapore public-transport data.

Covers the static BusStops dataset (paginated, cached locally with provenance)
and live per-stop bus arrivals. Requires a free LTA DataMall account key in
LTA_DATAMALL_ACCOUNT_KEY; every call without it, or any failed call, returns
unresolved. Distances computed here are straight-line metres and are labelled
as such — they are never commute times.
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .base import unresolved, verified
from .http import AdapterHTTPError, get_json

BASE_URL = "https://datamall2.mytransport.sg/ltaodataservice"
PAGE_SIZE = 500  # DataMall returns at most 500 rows per request.
MAX_PAGES = 30
DEFAULT_CACHE_PATH = (
    Path(__file__).resolve().parents[2] / "artifacts" / "enrichment" / "lta_bus_stops_cache.json"
)
PROVIDER = "lta_datamall"


def account_key() -> str:
    return os.getenv("LTA_DATAMALL_ACCOUNT_KEY", "").strip()


def _get(path: str) -> Any:
    return get_json(
        f"{BASE_URL}/{path}",
        headers={"AccountKey": account_key(), "accept": "application/json"},
        timeout=30,
    )


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(a))


def refresh_bus_stops(cache_path: Path = DEFAULT_CACHE_PATH) -> dict[str, Any]:
    """Download the full BusStops dataset and cache it with provenance."""
    if not account_key():
        return unresolved(PROVIDER, "missing_credentials", dataset="BusStops")
    stops: list[dict[str, Any]] = []
    try:
        for page in range(MAX_PAGES):
            payload = _get(f"BusStops?$skip={page * PAGE_SIZE}")
            rows = payload.get("value") or []
            for row in rows:
                try:
                    stops.append({
                        "code": str(row["BusStopCode"]),
                        "name": str(row.get("Description") or row["BusStopCode"]),
                        "road": row.get("RoadName"),
                        "latitude": float(row["Latitude"]),
                        "longitude": float(row["Longitude"]),
                    })
                except (KeyError, TypeError, ValueError):
                    continue  # Skip malformed rows rather than inventing fields.
            if len(rows) < PAGE_SIZE:
                break
        else:
            return unresolved(PROVIDER, "pagination_overflow", dataset="BusStops")
    except AdapterHTTPError as exc:
        return unresolved(PROVIDER, exc.reason, dataset="BusStops")
    if not stops:
        return unresolved(PROVIDER, "empty_dataset", dataset="BusStops")

    cache = {
        "provider": PROVIDER,
        "source": f"{BASE_URL}/BusStops",
        "dataset": "BusStops",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "count": len(stops),
        "stops": stops,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
    return verified(PROVIDER, cache["source"], {"count": len(stops), "cache_path": str(cache_path)})


def load_cached_bus_stops(cache_path: Path = DEFAULT_CACHE_PATH) -> dict[str, Any] | None:
    if not cache_path.exists():
        return None
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if cache.get("provider") != PROVIDER or not cache.get("stops"):
        return None
    return cache


def bus_stops_near(
    latitude: float,
    longitude: float,
    radius_m: int = 500,
    limit: int = 5,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> dict[str, Any]:
    """Nearest bus stops from the cached authoritative dataset (refreshing if needed)."""
    cache = load_cached_bus_stops(cache_path)
    if cache is None:
        refresh = refresh_bus_stops(cache_path)
        if refresh["status"] != "verified":
            return refresh
        cache = load_cached_bus_stops(cache_path)
        if cache is None:
            return unresolved(PROVIDER, "cache_write_failed", dataset="BusStops")

    nearby = []
    for stop in cache["stops"]:
        distance = _haversine_m(latitude, longitude, stop["latitude"], stop["longitude"])
        if distance <= radius_m:
            nearby.append({
                "name": stop["name"],
                "bus_stop_code": stop["code"],
                "road": stop.get("road"),
                "latitude": stop["latitude"],
                "longitude": stop["longitude"],
                "straight_line_distance_m": round(distance),
            })
    nearby.sort(key=lambda stop: stop["straight_line_distance_m"])
    return verified(
        PROVIDER,
        cache["source"],
        {"bus_stops": nearby[:limit]},
        dataset_fetched_at=cache["fetched_at"],
        dataset_count=cache["count"],
        distance_semantics="straight_line_only_not_commute",
        search_radius_m=radius_m,
    )


def bus_arrivals(bus_stop_code: str) -> dict[str, Any]:
    """Live arrivals for one stop — real-time proof that the key works."""
    if not account_key():
        return unresolved(PROVIDER, "missing_credentials", dataset="BusArrivalv2")
    try:
        payload = _get(f"v3/BusArrival?BusStopCode={bus_stop_code}")
    except AdapterHTTPError as exc:
        return unresolved(PROVIDER, exc.reason, dataset="BusArrivalv2", bus_stop_code=bus_stop_code)
    services = payload.get("Services") or []
    arrivals = []
    for service in services:
        eta = ((service.get("NextBus") or {}).get("EstimatedArrival") or "").strip()
        arrivals.append({"service": service.get("ServiceNo"), "next_arrival": eta or None})
    return verified(
        PROVIDER,
        f"{BASE_URL}/v3/BusArrival?BusStopCode={bus_stop_code}",
        {"bus_stop_code": bus_stop_code, "services": arrivals},
    )


def main() -> None:  # pragma: no cover - thin CLI probe
    import argparse

    parser = argparse.ArgumentParser(description="Probe the LTA DataMall adapter")
    parser.add_argument("--refresh-stops", action="store_true")
    parser.add_argument("--near", nargs=2, type=float, metavar=("LAT", "LON"))
    parser.add_argument("--arrivals", metavar="BUS_STOP_CODE")
    args = parser.parse_args()
    if args.refresh_stops:
        print(json.dumps(refresh_bus_stops(), indent=2))
    if args.near:
        print(json.dumps(bus_stops_near(args.near[0], args.near[1]), indent=2))
    if args.arrivals:
        print(json.dumps(bus_arrivals(args.arrivals), indent=2))
    if not (args.refresh_stops or args.near or args.arrivals):
        state = "key_present" if account_key() else "missing_credentials"
        print(json.dumps({"provider": PROVIDER, "credential_state": state}))


if __name__ == "__main__":
    main()
