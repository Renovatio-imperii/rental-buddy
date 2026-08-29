"""Contract for a real map/transit routing provider."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RouteRequest:
    origin_latitude: float
    origin_longitude: float
    destination_latitude: float
    destination_longitude: float
    mode: str = "public_transport"


class RoutingProvider(Protocol):
    def route(self, request: RouteRequest) -> dict: ...


def route_is_within_limit(result: dict, maximum_minutes: int) -> bool | None:
    """Return None when the route is unresolved; never turn missing data into False."""
    if result.get("status") != "verified" or result.get("duration_minutes") is None:
        return None
    return float(result["duration_minutes"]) <= maximum_minutes

