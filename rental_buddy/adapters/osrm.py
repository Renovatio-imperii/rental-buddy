"""OSRM demo-server routing: a real route calculation that needs no credentials.

OSRM offers driving/walking/cycling only. The mode is reported exactly as
calculated; it must never be presented as public-transport time.
"""

from __future__ import annotations

from typing import Any

from .base import unresolved, verified
from .http import AdapterHTTPError, get_json
from .routing import RouteRequest

ENDPOINT = "https://router.project-osrm.org/route/v1"
_PROFILES = {"driving": "driving", "walking": "foot", "cycling": "bike"}


def route(request: RouteRequest, mode: str = "driving") -> dict[str, Any]:
    profile = _PROFILES.get(mode)
    if profile is None:
        return unresolved("osrm_demo_server", f"unsupported_mode_{mode}", mode=mode)
    url = (
        f"{ENDPOINT}/{profile}/"
        f"{request.origin_longitude},{request.origin_latitude};"
        f"{request.destination_longitude},{request.destination_latitude}"
        "?overview=false"
    )
    try:
        payload = get_json(url, timeout=25)
    except AdapterHTTPError as exc:
        return unresolved("osrm_demo_server", exc.reason, mode=mode)
    routes = payload.get("routes") or []
    if payload.get("code") != "Ok" or not routes:
        return unresolved("osrm_demo_server", str(payload.get("code") or "no_route"), mode=mode)
    best = routes[0]
    try:
        duration_minutes = round(float(best["duration"]) / 60.0, 1)
        distance_km = round(float(best["distance"]) / 1000.0, 2)
    except (KeyError, TypeError, ValueError):
        return unresolved("osrm_demo_server", "malformed_result", mode=mode)
    return verified(
        "osrm_demo_server",
        url,
        {"distance_km": distance_km},
        duration_minutes=duration_minutes,
        mode=mode,
    )
