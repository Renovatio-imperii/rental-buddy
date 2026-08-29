"""Nearby restaurant discovery with Foursquare first and OpenStreetMap fallback.

The caller supplies a verified apartment coordinate. Every returned venue keeps
its provider ID, coordinate, source, and straight-line distance. Foursquare can
rank by rating when configured; the OpenStreetMap fallback is explicitly ranked
by distance and must never be presented as a quality or popularity ranking.
"""

from __future__ import annotations

import math
import os
import json
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .base import unresolved, verified
from .http import AdapterHTTPError, get_json, post_json
from ..config import restaurant_snapshot_path

FOURSQUARE_ENDPOINT = "https://places-api.foursquare.com/places/search"
OVERPASS_ENDPOINT = "https://overpass-api.de/api/interpreter"
OVERPASS_FALLBACK_ENDPOINT = "https://overpass.private.coffee/api/interpreter"
OVERPASS_ENDPOINTS = (OVERPASS_ENDPOINT, OVERPASS_FALLBACK_ENDPOINT)
FOURSQUARE_PROVIDER = "foursquare_places"
OVERPASS_PROVIDER = "overpass_openstreetmap"
SNAPSHOT_PROVIDER = "openstreetmap_snapshot"
FOURSQUARE_API_VERSION = "2025-06-17"

_OVERPASS_QUERY = """
[out:json][timeout:25];
(
  nwr(around:{radius},{lat},{lon})[amenity~"^(restaurant|cafe|fast_food|food_court)$"];
);
out center tags;
"""


def preferred_provider() -> str:
    return FOURSQUARE_PROVIDER if os.getenv("FOURSQUARE_API_KEY", "").strip() else OVERPASS_PROVIDER


def nearby_restaurants(
    latitude: float,
    longitude: float,
    radius_m: int = 1500,
    limit: int = 30,
) -> dict[str, Any]:
    """Return sourced nearby food venues for one verified apartment coordinate."""
    latitude, longitude, radius_m, limit = _validated(latitude, longitude, radius_m, limit)
    key = os.getenv("FOURSQUARE_API_KEY", "").strip()
    preferred_error: str | None = None
    if key:
        result = _foursquare(latitude, longitude, radius_m, limit, key)
        if result["status"] == "verified":
            return result
        preferred_error = result.get("reason")

    fallback = _overpass(latitude, longitude, radius_m, limit)
    if fallback.get("status") == "verified":
        if preferred_error:
            fallback["preferred_provider"] = FOURSQUARE_PROVIDER
            fallback["preferred_provider_error"] = preferred_error
        return fallback

    snapshot = _snapshot(latitude, longitude, radius_m, limit)
    if snapshot.get("status") == "verified":
        snapshot["live_provider"] = fallback.get("provider", OVERPASS_PROVIDER)
        snapshot["live_provider_error"] = fallback.get("reason", "provider_unavailable")
        if preferred_error:
            snapshot["preferred_provider"] = FOURSQUARE_PROVIDER
            snapshot["preferred_provider_error"] = preferred_error
        return snapshot

    if preferred_error:
        fallback["preferred_provider"] = FOURSQUARE_PROVIDER
        fallback["preferred_provider_error"] = preferred_error
    return fallback


def _validated(latitude: float, longitude: float, radius_m: int, limit: int) -> tuple[float, float, int, int]:
    latitude, longitude = float(latitude), float(longitude)
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("restaurant search coordinate is invalid")
    radius_m = max(100, min(int(radius_m), 5000))
    limit = max(1, min(int(limit), 30))
    return latitude, longitude, radius_m, limit


def _foursquare(latitude: float, longitude: float, radius_m: int, limit: int, key: str) -> dict[str, Any]:
    params = urlencode({
        "query": "restaurant",
        "ll": f"{latitude:.7f},{longitude:.7f}",
        "radius": radius_m,
        "limit": limit,
        "sort": "RATING",
        "fields": (
            "fsq_place_id,name,latitude,longitude,geocodes,location,categories,"
            "distance,rating,price,website"
        ),
    })
    source = f"{FOURSQUARE_ENDPOINT}?{params}"
    try:
        payload = get_json(
            source,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {key}",
                "X-Places-Api-Version": FOURSQUARE_API_VERSION,
            },
            timeout=20,
        )
    except AdapterHTTPError as exc:
        return unresolved(FOURSQUARE_PROVIDER, exc.reason)

    items: list[dict[str, Any]] = []
    for place in payload.get("results") or payload.get("places") or []:
        lat, lon = _place_coordinate(place)
        name = str(place.get("name") or "").strip()
        place_id = str(place.get("fsq_place_id") or place.get("fsq_id") or place.get("id") or "").strip()
        if not name or not place_id or lat is None or lon is None:
            continue
        categories = []
        for category in place.get("categories") or []:
            label = category.get("name") or category.get("short_name") or category.get("label")
            if label:
                categories.append(str(label))
        distance = place.get("distance")
        if not isinstance(distance, (int, float)):
            distance = round(_haversine_m(latitude, longitude, lat, lon))
        location = place.get("location") or {}
        item = {
            "provider_place_id": place_id,
            "name": name,
            "latitude": lat,
            "longitude": lon,
            "straight_line_distance_m": round(float(distance)),
            "categories": categories,
            "address": location.get("formatted_address") or location.get("address"),
            "rating": _number_or_none(place.get("rating")),
            "review_count": _integer_or_none(place.get("stats", {}).get("total_ratings") if isinstance(place.get("stats"), dict) else place.get("rating_count")),
            "price_level": _integer_or_none(place.get("price")),
            "website": place.get("website"),
        }
        items.append(item)

    return verified(
        FOURSQUARE_PROVIDER,
        FOURSQUARE_ENDPOINT,
        _dedupe(items, limit),
        search_radius_m=radius_m,
        requested_limit=limit,
        distance_semantics="straight_line_only_not_walking_time",
        ranking_semantics="provider_rating",
        attribution="Powered by Foursquare",
    )


def _overpass(latitude: float, longitude: float, radius_m: int, limit: int) -> dict[str, Any]:
    query = _OVERPASS_QUERY.format(radius=radius_m, lat=latitude, lon=longitude)
    payload = None
    source = None
    failures = []
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            payload = post_json(endpoint, urlencode({"data": query}), timeout=40)
            source = endpoint
            break
        except AdapterHTTPError as exc:
            failures.append(f"{endpoint}:{exc.reason}")
    if payload is None or source is None:
        return unresolved(
            OVERPASS_PROVIDER,
            failures[-1].rsplit(":", 1)[-1] if failures else "provider_unavailable",
            attempted_sources=list(OVERPASS_ENDPOINTS),
        )

    items: list[dict[str, Any]] = []
    for element in payload.get("elements") or []:
        tags = element.get("tags") or {}
        name = str(tags.get("name") or "").strip()
        lat = element.get("lat") or (element.get("center") or {}).get("lat")
        lon = element.get("lon") or (element.get("center") or {}).get("lon")
        if not name or lat is None or lon is None:
            continue
        lat, lon = float(lat), float(lon)
        element_type, element_id = element.get("type"), element.get("id")
        provider_id = f"{element_type}/{element_id}"
        cuisine = [part.strip() for part in str(tags.get("cuisine") or "").split(";") if part.strip()]
        category = str(tags.get("amenity") or "restaurant").replace("_", " ")
        items.append({
            "provider_place_id": provider_id,
            "name": name,
            "latitude": lat,
            "longitude": lon,
            "straight_line_distance_m": round(_haversine_m(latitude, longitude, lat, lon)),
            "categories": [category, *cuisine],
            "address": _osm_address(tags),
            "rating": None,
            "review_count": None,
            "price_level": None,
            "website": tags.get("website") or tags.get("contact:website"),
            "source_url": f"https://www.openstreetmap.org/{provider_id}",
        })

    items.sort(key=lambda item: (item["straight_line_distance_m"], item["name"].casefold()))
    return verified(
        OVERPASS_PROVIDER,
        source,
        _dedupe(items, limit),
        search_radius_m=radius_m,
        requested_limit=limit,
        distance_semantics="straight_line_only_not_walking_time",
        ranking_semantics="nearest_named_food_places_not_quality_rank",
        attribution="© OpenStreetMap contributors",
    )


def _snapshot(
    latitude: float,
    longitude: float,
    radius_m: int,
    limit: int,
    path: Path | None = None,
) -> dict[str, Any]:
    """Query the countrywide OSM fallback without preselecting apartment buildings."""
    database = path or restaurant_snapshot_path()
    if not database.exists():
        return unresolved(SNAPSHOT_PROVIDER, "snapshot_not_available")
    lat_delta = radius_m / 111_320
    lon_delta = radius_m / (111_320 * max(0.01, math.cos(math.radians(latitude))))
    try:
        uri = f"file:{database.resolve().as_posix()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            rows = connection.execute(
                "SELECT provider_place_id, name, latitude, longitude, categories_json,"
                " address, website, source_url FROM food_places"
                " WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (latitude - lat_delta, latitude + lat_delta, longitude - lon_delta, longitude + lon_delta),
            ).fetchall()
            metadata = dict(connection.execute("SELECT key, value FROM metadata"))
    except (sqlite3.Error, OSError) as exc:
        return unresolved(SNAPSHOT_PROVIDER, f"snapshot_{type(exc).__name__}")

    items = []
    for row in rows:
        distance = round(_haversine_m(latitude, longitude, row[2], row[3]))
        if distance > radius_m:
            continue
        try:
            categories = json.loads(row[4])
        except (json.JSONDecodeError, TypeError):
            categories = []
        items.append({
            "provider_place_id": row[0],
            "name": row[1],
            "latitude": row[2],
            "longitude": row[3],
            "straight_line_distance_m": distance,
            "categories": categories,
            "address": row[5],
            "rating": None,
            "review_count": None,
            "price_level": None,
            "website": row[6],
            "source_url": row[7],
        })
    items.sort(key=lambda item: (item["straight_line_distance_m"], item["name"].casefold()))
    return verified(
        SNAPSHOT_PROVIDER,
        f"{database.name}#food_places",
        _dedupe(items, limit),
        search_radius_m=radius_m,
        requested_limit=limit,
        distance_semantics="straight_line_only_not_walking_time",
        ranking_semantics="nearest_named_food_places_not_quality_rank",
        attribution=metadata.get("attribution", "© OpenStreetMap contributors"),
        data_vintage=metadata.get("built_at"),
        snapshot_source=metadata.get("source_endpoint"),
        snapshot_scope="all_named_food_places_within_singapore",
    )


def _place_coordinate(place: dict[str, Any]) -> tuple[float | None, float | None]:
    lat, lon = place.get("latitude"), place.get("longitude")
    if lat is None or lon is None:
        geocodes = place.get("geocodes") or {}
        main = geocodes.get("main") or geocodes.get("drop_off") or {}
        lat, lon = main.get("latitude"), main.get("longitude")
    try:
        return float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None


def _dedupe(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result = []
    for item in items:
        key = str(item["provider_place_id"])
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
        if len(result) >= limit:
            break
    return result


def _osm_address(tags: dict[str, Any]) -> str | None:
    parts = [tags.get("addr:housenumber"), tags.get("addr:street")]
    value = " ".join(str(part).strip() for part in parts if part)
    return value or None


def _number_or_none(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _integer_or_none(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_earth_m = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_earth_m * math.asin(math.sqrt(a))
