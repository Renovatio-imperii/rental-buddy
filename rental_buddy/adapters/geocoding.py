"""Real geocoding for buildings and workplaces.

Order of truth: OneMap (Singapore authority, needs a free API token) first when
credentials exist, then Nominatim/OpenStreetMap (keyless). Failure is unresolved,
never a guessed coordinate.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .base import unresolved, verified
from .http import AdapterHTTPError, get_json
from .onemap import onemap_token

NOMINATIM_ENDPOINT = "https://nominatim.openstreetmap.org/search"
ONEMAP_SEARCH_ENDPOINT = "https://www.onemap.gov.sg/api/common/elastic/search"


def geocode(query: str) -> dict[str, Any]:
    """Resolve a place name to coordinates with provider and source recorded."""
    text = str(query or "").strip()
    if not text:
        return unresolved("geocoding", "empty_query")

    token = onemap_token()
    if token:
        result = _geocode_onemap(text, token)
        if result["status"] == "verified":
            return result

    return _geocode_nominatim(text)


def _geocode_onemap(query: str, token: str) -> dict[str, Any]:
    url = f"{ONEMAP_SEARCH_ENDPOINT}?searchVal={quote(query)}&returnGeom=Y&getAddrDetails=Y&pageNum=1"
    try:
        payload = get_json(url, headers={"Authorization": token})
    except AdapterHTTPError as exc:
        return unresolved("onemap", exc.reason, query=query)
    results = payload.get("results") or []
    if not results:
        return unresolved("onemap", "no_match", query=query)
    top = results[0]
    try:
        latitude, longitude = float(top["LATITUDE"]), float(top["LONGITUDE"])
    except (KeyError, TypeError, ValueError):
        return unresolved("onemap", "malformed_result", query=query)
    return verified(
        "onemap",
        url,
        {"matched_name": top.get("SEARCHVAL"), "address": top.get("ADDRESS")},
        latitude=latitude,
        longitude=longitude,
        query=query,
    )


def _geocode_nominatim(query: str) -> dict[str, Any]:
    search = query if "singapore" in query.lower() else f"{query}, Singapore"
    url = (
        f"{NOMINATIM_ENDPOINT}?q={quote(search)}&format=jsonv2&limit=1"
        "&countrycodes=sg&addressdetails=0"
    )
    try:
        payload = get_json(url)
    except AdapterHTTPError as exc:
        return unresolved("nominatim_openstreetmap", exc.reason, query=query)
    if not isinstance(payload, list) or not payload:
        return unresolved("nominatim_openstreetmap", "no_match", query=query)
    top = payload[0]
    try:
        latitude, longitude = float(top["lat"]), float(top["lon"])
    except (KeyError, TypeError, ValueError):
        return unresolved("nominatim_openstreetmap", "malformed_result", query=query)
    return verified(
        "nominatim_openstreetmap",
        url,
        {"matched_name": top.get("display_name"), "osm_id": top.get("osm_id")},
        latitude=latitude,
        longitude=longitude,
        query=query,
    )
