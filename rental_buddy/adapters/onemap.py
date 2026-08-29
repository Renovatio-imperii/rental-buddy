"""OneMap Singapore adapter: auth token + real public-transport routing.

Requires a free OneMap account. Provide either ONEMAP_TOKEN directly or
ONEMAP_EMAIL/ONEMAP_PASSWORD so a token can be requested. Without credentials
every call returns unresolved.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from .base import unresolved, verified
from .http import AdapterHTTPError, get_json, post_json
from .routing import RouteRequest

AUTH_ENDPOINT = "https://www.onemap.gov.sg/api/auth/post/getToken"
ROUTE_ENDPOINT = "https://www.onemap.gov.sg/api/public/routingsvc/route"
SGT = timezone(timedelta(hours=8))

_token_cache: dict[str, str] = {}


def onemap_token() -> str | None:
    """Return a OneMap API token from the environment or by authenticating."""
    direct = os.getenv("ONEMAP_TOKEN", "").strip()
    if direct:
        return direct
    if "token" in _token_cache:
        return _token_cache["token"]
    email = os.getenv("ONEMAP_EMAIL", "").strip()
    password = os.getenv("ONEMAP_PASSWORD", "").strip()
    if not email or not password:
        return None
    try:
        payload = post_json(AUTH_ENDPOINT, {"email": email, "password": password})
    except AdapterHTTPError:
        return None
    token = str(payload.get("access_token") or "").strip()
    if token:
        _token_cache["token"] = token
        return token
    return None


def public_transport_route(request: RouteRequest, when: datetime | None = None) -> dict[str, Any]:
    """Calculate a real public-transport journey via OneMap's routing service."""
    token = onemap_token()
    if not token:
        return unresolved("onemap_routing", "missing_credentials", mode="public_transport")

    when = when or datetime.now(SGT)
    query = urlencode({
        "start": f"{request.origin_latitude},{request.origin_longitude}",
        "end": f"{request.destination_latitude},{request.destination_longitude}",
        "routeType": "pt",
        "date": when.strftime("%m-%d-%Y"),
        "time": when.strftime("%H:%M:%S"),
        "mode": "TRANSIT",
        "numItineraries": "1",
    })
    url = f"{ROUTE_ENDPOINT}?{query}"
    try:
        payload = get_json(url, headers={"Authorization": token}, timeout=30)
    except AdapterHTTPError as exc:
        return unresolved("onemap_routing", exc.reason, mode="public_transport")

    itineraries = ((payload.get("plan") or {}).get("itineraries")) or []
    if not itineraries:
        return unresolved("onemap_routing", "no_itinerary", mode="public_transport")
    best = itineraries[0]
    try:
        duration_minutes = round(float(best["duration"]) / 60.0, 1)
    except (KeyError, TypeError, ValueError):
        return unresolved("onemap_routing", "malformed_result", mode="public_transport")
    return verified(
        "onemap_routing",
        ROUTE_ENDPOINT,
        {
            "transfers": best.get("transfers"),
            "walk_distance_m": best.get("walkDistance"),
            "departure_planned_for": when.isoformat(),
        },
        duration_minutes=duration_minutes,
        mode="public_transport",
    )
