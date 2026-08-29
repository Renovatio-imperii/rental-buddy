"""Location enrichment pipeline: attach real, sourced commute and amenity facts
to the strongest engine candidates and write an evidence artifact.

Every live fact keeps provider, source, and checked time. Every failure stays
unresolved. The historical rental evidence is never modified and no candidate
is removed because enrichment failed.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..engine import RentalSearch, recommend
from ..lifestyle import FILTERS, UNKNOWN_POLICIES, apply_filters, parse_preferences
from . import amenities as amenities_adapter
from . import geocoding as geocoding_adapter
from . import local_locations
from . import lta_datamall
from . import onemap as onemap_adapter
from . import osrm as osrm_adapter
from .routing import RouteRequest, route_is_within_limit

DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parents[2] / "artifacts" / "enrichment"
_POLITE_DELAY_SECONDS = 1.1  # Nominatim and Overpass ask for ~1 request/second.


def _route_with_best_provider(request: RouteRequest) -> dict[str, Any]:
    """Prefer real public transport (OneMap, needs credentials); fall back to a
    real OSRM driving route, honestly labelled as driving."""
    result = onemap_adapter.public_transport_route(request)
    if result["status"] == "verified" or result.get("reason") != "missing_credentials":
        return result
    return osrm_adapter.route(request, mode="driving")


def enrich_candidate(
    candidate: dict[str, Any],
    workplace_geocode: dict[str, Any] | None,
    maximum_commute_minutes: int | None,
    geocode: Callable[[str], dict[str, Any]] = geocoding_adapter.geocode,
    route: Callable[[RouteRequest], dict[str, Any]] = _route_with_best_provider,
    nearby: Callable[[float, float], dict[str, Any]] = amenities_adapter.nearby_amenities,
    sleep: Callable[[float], None] = time.sleep,
    locate: Callable[[str], dict[str, Any]] = local_locations.lookup_project,
) -> dict[str, Any]:
    """Enrich one candidate in place; returns a log entry describing what happened."""
    log: dict[str, Any] = {"candidate_id": candidate["candidate_id"], "building": candidate["building"]}

    # The packaged OneMap snapshot is authoritative and needs no network, so it
    # answers first; the live geocoders only cover what it could not resolve.
    building_geocode = locate(candidate.get("normalized_building") or candidate["building"])
    log["snapshot_lookup"] = building_geocode
    if building_geocode["status"] != "verified":
        building_geocode = geocode(f"{candidate['building']}, Singapore")
        log["building_geocode"] = building_geocode
        sleep(_POLITE_DELAY_SECONDS)

    if building_geocode["status"] == "verified":
        candidate["location"] = {
            "status": "verified",
            "latitude": building_geocode["latitude"],
            "longitude": building_geocode["longitude"],
            "provider": building_geocode["provider"],
            "source": building_geocode["source"],
            "checked_at": building_geocode["checked_at"],
        }
    else:
        candidate["location"] = {
            "status": "unresolved",
            "provider": building_geocode.get("provider"),
            "reason": building_geocode.get("reason"),
            "checked_at": building_geocode.get("checked_at"),
        }

    _enrich_commute(candidate, building_geocode, workplace_geocode, maximum_commute_minutes, route, log)
    _enrich_nearby(candidate, building_geocode, nearby, log)
    sleep(_POLITE_DELAY_SECONDS)
    return log


def _enrich_commute(
    candidate: dict[str, Any],
    building_geocode: dict[str, Any],
    workplace_geocode: dict[str, Any] | None,
    maximum_commute_minutes: int | None,
    route: Callable[[RouteRequest], dict[str, Any]],
    log: dict[str, Any],
) -> None:
    commute = candidate["commute"]
    if workplace_geocode is None:
        commute.update({"status": "not_requested", "reason": "no_workplace_given"})
        return
    if workplace_geocode["status"] != "verified":
        commute.update({
            "status": "unresolved",
            "reason": f"workplace_geocode_{workplace_geocode.get('reason', 'failed')}",
            "provider": workplace_geocode.get("provider"),
            "checked_at": workplace_geocode.get("checked_at"),
        })
        return
    if building_geocode["status"] != "verified":
        commute.update({
            "status": "unresolved",
            "reason": f"building_geocode_{building_geocode.get('reason', 'failed')}",
            "provider": building_geocode.get("provider"),
            "checked_at": building_geocode.get("checked_at"),
        })
        return

    result = route(RouteRequest(
        origin_latitude=building_geocode["latitude"],
        origin_longitude=building_geocode["longitude"],
        destination_latitude=workplace_geocode["latitude"],
        destination_longitude=workplace_geocode["longitude"],
    ))
    log["route"] = result
    if result["status"] != "verified":
        commute.update({
            "status": "unresolved",
            "reason": result.get("reason"),
            "provider": result.get("provider"),
            "checked_at": result.get("checked_at"),
        })
        return

    within = None
    if maximum_commute_minutes is not None:
        within = route_is_within_limit(result, maximum_commute_minutes)
    commute.update({
        "status": "verified",
        "minutes": result["duration_minutes"],
        "mode": result["mode"],
        "provider": result["provider"],
        "source": result["source"],
        "checked_at": result["checked_at"],
        "within_limit": within,
        "workplace_location": {
            "label": commute.get("workplace") or "workplace",
            "latitude": workplace_geocode["latitude"],
            "longitude": workplace_geocode["longitude"],
            "provider": workplace_geocode.get("provider"),
        },
    })
    mode_label = str(result["mode"]).replace("_", " ")
    candidate["reasons"].append(
        f"Verified {mode_label} route of about {result['duration_minutes']:.0f} minutes "
        f"to the workplace ({result['provider']})."
    )
    if within is False:
        candidate["warnings"].append(
            f"Verified {mode_label} commute of {result['duration_minutes']:.0f} minutes "
            f"exceeds the requested {maximum_commute_minutes}-minute limit."
        )


def _enrich_nearby(
    candidate: dict[str, Any],
    building_geocode: dict[str, Any],
    nearby: Callable[[float, float], dict[str, Any]],
    log: dict[str, Any],
) -> None:
    if building_geocode["status"] != "verified":
        candidate["nearby"].update({
            "status": "unresolved",
            "reason": f"building_geocode_{building_geocode.get('reason', 'failed')}",
        })
        return
    result = nearby(building_geocode["latitude"], building_geocode["longitude"])
    log["nearby"] = {key: result.get(key) for key in ("status", "provider", "reason", "checked_at")}
    if result["status"] != "verified":
        candidate["nearby"].update({
            "status": "unresolved",
            "reason": result.get("reason"),
            "provider": result.get("provider"),
            "checked_at": result.get("checked_at"),
        })
        return
    candidate["nearby"].update({
        "status": "verified",
        "provider": result["provider"],
        "source": result["source"],
        "checked_at": result["checked_at"],
        "distance_semantics": result["distance_semantics"],
        **result["payload"],
    })
    _overlay_authoritative_bus_stops(candidate, building_geocode, log)


def _overlay_authoritative_bus_stops(
    candidate: dict[str, Any],
    building_geocode: dict[str, Any],
    log: dict[str, Any],
) -> None:
    """Prefer LTA DataMall's official bus-stop registry over OpenStreetMap when a
    key is configured. Failure leaves the OpenStreetMap result untouched."""
    if not lta_datamall.account_key():
        return
    result = lta_datamall.bus_stops_near(
        building_geocode["latitude"], building_geocode["longitude"]
    )
    log["lta_bus_stops"] = {key: result.get(key) for key in ("status", "reason", "checked_at")}
    if result["status"] != "verified":
        return
    candidate["nearby"].update({
        "bus_stops": result["payload"]["bus_stops"],
        "bus_stops_provider": result["provider"],
        "bus_stops_source": result["source"],
        "bus_stops_dataset_fetched_at": result["dataset_fetched_at"],
        "bus_stops_checked_at": result["checked_at"],
    })


def enrich_result(
    result: dict[str, Any],
    enrich_top: int = 3,
    geocode: Callable[[str], dict[str, Any]] = geocoding_adapter.geocode,
    route: Callable[[RouteRequest], dict[str, Any]] = _route_with_best_provider,
    nearby: Callable[[float, float], dict[str, Any]] = amenities_adapter.nearby_amenities,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Enrich the top candidates of an engine result in place; return the run log."""
    request = result["request"]
    workplace_geocode = None
    if request.get("workplace"):
        workplace_geocode = geocode(str(request["workplace"]))
        sleep(_POLITE_DELAY_SECONDS)

    logs = [
        enrich_candidate(
            candidate,
            workplace_geocode,
            request.get("maximum_commute_minutes"),
            geocode=geocode,
            route=route,
            nearby=nearby,
            sleep=sleep,
        )
        for candidate in result["candidates"][:enrich_top]
    ]

    commute_verified = sum(1 for c in result["candidates"] if c["commute"].get("status") == "verified")
    nearby_verified = sum(1 for c in result["candidates"] if c["nearby"].get("status") == "verified")
    result["summary"]["commute_truth"] = (
        f"verified by a real routing provider for {commute_verified} of "
        f"{len(result['candidates'])} candidates; others unverified"
        if commute_verified
        else result["summary"]["commute_truth"]
    )
    result["summary"]["enrichment"] = {
        "enriched_candidates": len(logs),
        "commute_verified": commute_verified,
        "nearby_verified": nearby_verified,
        "workplace_geocode_status": (workplace_geocode or {}).get("status", "not_requested"),
        "ran_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"workplace_geocode": workplace_geocode, "candidates": logs}


def write_artifact(result: dict[str, Any], run_log: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"enrichment-{stamp}.json"
    path.write_text(
        json.dumps({"result": result, "enrichment_log": run_log}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich top rental candidates with real location facts")
    parser.add_argument("--budget", type=float, required=True)
    parser.add_argument("--min-sqft", type=float, required=True)
    parser.add_argument("--bedrooms", type=int, default=None)
    parser.add_argument("--workplace", default="")
    parser.add_argument("--max-commute", type=int, default=None)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--enrich-top", type=int, default=3)
    parser.add_argument("--out", type=Path, default=DEFAULT_ARTIFACT_DIR)
    # Lifestyle preferences are applied after enrichment, because that is when
    # the evidence they judge actually exists.
    #
    # Two filters name the same thing as the search arguments above, so
    # registering them again makes argparse refuse to build the parser at all.
    # The search value is reused for those keys instead.
    search_provided = {"min_sqft", "bedrooms"}
    for definition in FILTERS:
        if definition.key in search_provided:
            continue
        parser.add_argument(f"--{definition.key.replace('_', '-')}", type=float, default=None,
                            help=f"{definition.label} ({definition.unit})")
    parser.add_argument("--unknown-policy", choices=list(UNKNOWN_POLICIES), default="keep",
                        help="what to do with candidates whose evidence is missing")
    args = parser.parse_args()

    result = recommend(RentalSearch(
        monthly_budget=args.budget,
        minimum_sqft=args.min_sqft,
        bedrooms=args.bedrooms,
        workplace=args.workplace,
        maximum_commute_minutes=args.max_commute,
        limit=args.limit,
    ))
    run_log = enrich_result(result, enrich_top=args.enrich_top)
    preferences = parse_preferences({d.key: getattr(args, d.key, None) for d in FILTERS})
    if preferences:
        result = apply_filters(result, preferences, unknown_policy=args.unknown_policy)
    path = write_artifact(result, run_log, args.out)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"\nArtifact written: {path}")


if __name__ == "__main__":
    main()
