"""Nearby daily-life amenities from OpenStreetMap via the Overpass API.

Distances returned here are straight-line metres from the building coordinate.
They are labelled as such and must never be presented as commute or walking time.
"""

from __future__ import annotations

import math
from typing import Any

from .base import unresolved, verified
from .http import AdapterHTTPError, post_json

ENDPOINT = "https://overpass-api.de/api/interpreter"
_PER_CATEGORY_LIMIT = 5

_QUERY_TEMPLATE = """
[out:json][timeout:25];
(
  node(around:{radius},{lat},{lon})[highway=bus_stop];
  node(around:{mrt_radius},{lat},{lon})[railway=station][station=subway];
  node(around:{radius},{lat},{lon})[shop~"^(supermarket|convenience)$"];
  way(around:{radius},{lat},{lon})[shop=supermarket];
  node(around:{school_radius},{lat},{lon})[amenity=school];
  way(around:{school_radius},{lat},{lon})[amenity=school];
);
out center tags;
"""


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_earth_m = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_earth_m * math.asin(math.sqrt(a))


def nearby_amenities(latitude: float, longitude: float, radius_m: int = 800) -> dict[str, Any]:
    query = _QUERY_TEMPLATE.format(
        radius=radius_m,
        mrt_radius=max(radius_m, 1200),
        school_radius=max(radius_m, 1000),
        lat=latitude,
        lon=longitude,
    )
    try:
        payload = post_json(ENDPOINT, f"data={query}", timeout=40)
    except AdapterHTTPError as exc:
        return unresolved("overpass_openstreetmap", exc.reason)

    buckets: dict[str, list[dict[str, Any]]] = {
        "bus_stops": [],
        "mrt_stations": [],
        "groceries": [],
        "schools": [],
    }
    for element in payload.get("elements") or []:
        tags = element.get("tags") or {}
        lat = element.get("lat") or (element.get("center") or {}).get("lat")
        lon = element.get("lon") or (element.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        entry = {
            "name": tags.get("name") or tags.get("ref") or "(unnamed)",
            "latitude": float(lat),
            "longitude": float(lon),
            "straight_line_distance_m": round(_haversine_m(latitude, longitude, float(lat), float(lon))),
            "osm_id": f"{element.get('type')}/{element.get('id')}",
        }
        if tags.get("highway") == "bus_stop":
            buckets["bus_stops"].append(entry)
        elif tags.get("railway") == "station":
            buckets["mrt_stations"].append(entry)
        elif tags.get("shop") in {"supermarket", "convenience"}:
            entry["kind"] = tags.get("shop")
            buckets["groceries"].append(entry)
        elif tags.get("amenity") == "school":
            buckets["schools"].append(entry)

    for key, values in buckets.items():
        deduped: dict[str, dict[str, Any]] = {}
        for item in sorted(values, key=lambda item: item["straight_line_distance_m"]):
            if item["name"] not in deduped:
                deduped[item["name"]] = item
        buckets[key] = list(deduped.values())[:_PER_CATEGORY_LIMIT]

    return verified(
        "overpass_openstreetmap",
        ENDPOINT,
        buckets,
        distance_semantics="straight_line_only_not_commute",
        search_radius_m=radius_m,
    )
