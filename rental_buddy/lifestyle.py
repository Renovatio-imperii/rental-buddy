"""Evidence-backed lifestyle filters.

A lifestyle preference is only ever enforced against evidence that was actually
retrieved. Every candidate gets an explicit verdict per filter:

``pass``         the sourced evidence satisfies the preference;
``fail``         the sourced evidence contradicts the preference;
``unevaluable``  no evidence exists to judge it — the provider failed, the lane
                 was never run, or the dataset does not carry the field.

``unevaluable`` is never collapsed into ``fail``. A blocked Overpass call is not
"no supermarkets nearby", and a routing timeout is not "too far to commute".
What happens to an unevaluable candidate is the renter's choice, expressed by
``unknown_policy``: ``keep`` (default, retained and warned) or ``exclude``.

Distances are straight-line metres from the building coordinate, because that is
what the amenity providers return. They are never presented as walking time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

UNKNOWN_POLICIES = ("keep", "exclude")

PASS = "pass"
FAIL = "fail"
UNEVALUABLE = "unevaluable"


@dataclass(frozen=True)
class FilterDefinition:
    """One renter-facing preference and the evidence it is allowed to use."""

    key: str
    label: str
    unit: str
    source: str
    measure: str
    unknown_reason: str
    evaluate: Callable[[dict[str, Any], Any], tuple[str, str]]

    def describe(self) -> dict[str, str]:
        return {
            "key": self.key,
            "label": self.label,
            "unit": self.unit,
            "source": self.source,
            "measure": self.measure,
            "unknown_data_policy": (
                "Reported as unevaluable when the evidence is missing or the provider failed; "
                "never counted as a failure."
            ),
        }


def _nearby_bucket(candidate: dict[str, Any], bucket: str) -> tuple[list[dict[str, Any]] | None, str]:
    """Return the sourced amenity list, or None with the reason it is unknown."""
    nearby = candidate.get("nearby") or {}
    status = nearby.get("status")
    if status == "verified":
        return list(nearby.get(bucket) or []), ""
    if status == "unresolved":
        return None, f"amenity lookup unresolved ({nearby.get('reason', 'unknown reason')})"
    return None, "amenity lane not run for this candidate"


def _nearest_within(
    candidate: dict[str, Any],
    bucket: str,
    limit_m: float,
    noun: str,
) -> tuple[str, str]:
    items, unknown = _nearby_bucket(candidate, bucket)
    if items is None:
        return UNEVALUABLE, unknown
    with_distance = [
        item for item in items
        if isinstance(item.get("straight_line_distance_m"), (int, float))
    ]
    if not with_distance:
        if items:
            return UNEVALUABLE, f"{noun} found but without a measured distance"
        # The provider answered and found nothing in its own search radius.
        return FAIL, f"no {noun} returned within the provider's search radius"
    nearest = min(with_distance, key=lambda item: item["straight_line_distance_m"])
    distance = round(float(nearest["straight_line_distance_m"]))
    name = str(nearest.get("name") or "unnamed")
    if distance <= limit_m:
        return PASS, f"{name} {distance} m away in a straight line (limit {round(limit_m)} m)"
    return FAIL, f"nearest {noun} is {name} at {distance} m in a straight line (limit {round(limit_m)} m)"


def _restaurants(candidate: dict[str, Any]) -> tuple[list[dict[str, Any]] | None, str]:
    block = candidate.get("restaurants") or {}
    status = block.get("status")
    if status == "verified":
        return list(block.get("places") or []), ""
    if status == "unresolved":
        return None, f"food lookup unresolved ({block.get('reason', 'unknown reason')})"
    return None, "food lane not run for this candidate"


def _evaluate_min_restaurants(candidate: dict[str, Any], wanted: Any) -> tuple[str, str]:
    places, unknown = _restaurants(candidate)
    if places is None:
        return UNEVALUABLE, unknown
    count = len(places)
    if count >= int(wanted):
        return PASS, f"{count} sourced food places nearby (wanted at least {int(wanted)})"
    return FAIL, f"only {count} sourced food places nearby (wanted at least {int(wanted)})"


def _evaluate_commute(candidate: dict[str, Any], limit_minutes: Any) -> tuple[str, str]:
    commute = candidate.get("commute") or {}
    status = commute.get("status")
    if status != "verified":
        reason = commute.get("reason") or status or "not checked"
        return UNEVALUABLE, f"no verified route ({reason})"
    minutes = commute.get("minutes")
    if not isinstance(minutes, (int, float)):
        return UNEVALUABLE, "route returned without a duration"
    mode = str(commute.get("mode") or "route").replace("_", " ")
    if float(minutes) <= float(limit_minutes):
        return PASS, f"{round(float(minutes))} min by {mode} (limit {int(limit_minutes)} min)"
    return FAIL, f"{round(float(minutes))} min by {mode} exceeds the {int(limit_minutes)} min limit"


def _evaluate_min_sqft(candidate: dict[str, Any], wanted: Any) -> tuple[str, str]:
    size = (candidate.get("unit_profile") or {}).get("size_sqft")
    if not isinstance(size, (int, float)):
        return UNEVALUABLE, "unit profile carries no floor area"
    if float(size) >= float(wanted):
        return PASS, f"{round(float(size)):,} sqft (wanted at least {round(float(wanted)):,})"
    return FAIL, f"{round(float(size)):,} sqft is below the {round(float(wanted)):,} sqft minimum"


def _evaluate_bedrooms(candidate: dict[str, Any], wanted: Any) -> tuple[str, str]:
    bedrooms = (candidate.get("unit_profile") or {}).get("bedrooms")
    try:
        actual = int(str(bedrooms))
    except (TypeError, ValueError):
        return UNEVALUABLE, "unit profile carries no bedroom count"
    if actual == int(wanted):
        return PASS, f"{actual} bedroom profile"
    return FAIL, f"{actual} bedroom profile, not {int(wanted)}"


FILTERS: tuple[FilterDefinition, ...] = (
    FilterDefinition(
        key="grocery_within_m",
        label="Supermarket nearby",
        unit="metres (straight line)",
        source="OpenStreetMap via Overpass",
        measure="Straight-line distance from the building to the nearest sourced supermarket or convenience shop. Not walking time.",
        unknown_reason="amenity lane not run or provider unresolved",
        evaluate=lambda c, v: _nearest_within(c, "groceries", float(v), "supermarket"),
    ),
    FilterDefinition(
        key="mrt_within_m",
        label="MRT nearby",
        unit="metres (straight line)",
        source="OpenStreetMap via Overpass",
        measure="Straight-line distance from the building to the nearest sourced MRT station. Not walking time.",
        unknown_reason="amenity lane not run or provider unresolved",
        evaluate=lambda c, v: _nearest_within(c, "mrt_stations", float(v), "MRT station"),
    ),
    FilterDefinition(
        key="bus_within_m",
        label="Bus stop nearby",
        unit="metres (straight line)",
        source="LTA DataMall BusStops registry, falling back to OpenStreetMap",
        measure="Straight-line distance from the building to the nearest sourced bus stop. Not walking time.",
        unknown_reason="amenity lane not run or provider unresolved",
        evaluate=lambda c, v: _nearest_within(c, "bus_stops", float(v), "bus stop"),
    ),
    FilterDefinition(
        key="min_restaurants",
        label="Food options nearby",
        unit="count of sourced places",
        source="the food discovery lane's provider",
        measure="Number of food places the provider returned within its own search radius.",
        unknown_reason="food lane not run or provider unresolved",
        evaluate=_evaluate_min_restaurants,
    ),
    FilterDefinition(
        key="max_commute_minutes",
        label="Commute limit",
        unit="minutes",
        source="the routing provider that answered (OneMap public transport, else OSRM)",
        measure="Door-to-door duration from a verified route calculation, in the mode the provider actually used.",
        unknown_reason="no verified route",
        evaluate=_evaluate_commute,
    ),
    FilterDefinition(
        key="min_sqft",
        label="Minimum floor area",
        unit="square feet",
        source="packaged signed-rent underwriting (exact-size archetype)",
        measure="Floor area of the unit profile.",
        unknown_reason="unit profile carries no floor area",
        evaluate=_evaluate_min_sqft,
    ),
    FilterDefinition(
        key="bedrooms",
        label="Bedrooms",
        unit="count",
        source="packaged signed-rent underwriting",
        measure="Bedroom count of the unit profile.",
        unknown_reason="unit profile carries no bedroom count",
        evaluate=_evaluate_bedrooms,
    ),
)

FILTERS_BY_KEY = {definition.key: definition for definition in FILTERS}


def describe_filters() -> list[dict[str, str]]:
    """Machine-readable definitions so the interface never invents a filter's meaning."""
    return [definition.describe() for definition in FILTERS]


def parse_preferences(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only known filters carrying a usable numeric value."""
    preferences: dict[str, Any] = {}
    for key, value in (raw or {}).items():
        if key not in FILTERS_BY_KEY or value in (None, "", "any"):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number <= 0:
            continue
        preferences[key] = int(number) if number.is_integer() else number
    return preferences


def evaluate_candidate(candidate: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    """Judge one candidate against the active preferences, explaining every verdict."""
    checks = []
    for key, wanted in preferences.items():
        definition = FILTERS_BY_KEY[key]
        verdict, explanation = definition.evaluate(candidate, wanted)
        checks.append({
            "filter": key,
            "label": definition.label,
            "wanted": wanted,
            "unit": definition.unit,
            "verdict": verdict,
            "explanation": explanation,
            "source": definition.source,
        })
    return {
        "checks": checks,
        "passed": sum(1 for check in checks if check["verdict"] == PASS),
        "failed": sum(1 for check in checks if check["verdict"] == FAIL),
        "unevaluable": sum(1 for check in checks if check["verdict"] == UNEVALUABLE),
    }


def apply_filters(
    result: dict[str, Any],
    preferences: dict[str, Any],
    unknown_policy: str = "keep",
) -> dict[str, Any]:
    """Attach a filter evaluation to every candidate and drop only explicit failures.

    A candidate is removed when it genuinely fails a preference. A candidate that
    could not be judged is removed only if the renter asked for that, and either
    way the reason is recorded in the summary rather than disappearing silently.
    """
    if unknown_policy not in UNKNOWN_POLICIES:
        raise ValueError(f"unknown_policy must be one of {UNKNOWN_POLICIES}")
    if not preferences:
        return result

    kept: list[dict[str, Any]] = []
    removed_failed = 0
    removed_unevaluable = 0

    for candidate in result.get("candidates", []):
        evaluation = evaluate_candidate(candidate, preferences)
        evaluation["unknown_policy"] = unknown_policy
        candidate["filter_evaluation"] = evaluation

        if evaluation["failed"]:
            removed_failed += 1
            continue
        if evaluation["unevaluable"] and unknown_policy == "exclude":
            removed_unevaluable += 1
            continue

        if evaluation["unevaluable"]:
            unknown_labels = [
                check["label"] for check in evaluation["checks"] if check["verdict"] == UNEVALUABLE
            ]
            candidate.setdefault("warnings", []).append(
                "Kept without evidence for: " + ", ".join(unknown_labels)
                + ". This is missing evidence, not a passing result."
            )
        for check in evaluation["checks"]:
            if check["verdict"] == PASS:
                candidate.setdefault("reasons", []).append(
                    f"{check['label']}: {check['explanation']}."
                )
        kept.append(candidate)

    result["candidates"] = kept
    result.setdefault("summary", {})["lifestyle_filters"] = {
        "applied": [
            {"filter": key, "wanted": value, "unit": FILTERS_BY_KEY[key].unit}
            for key, value in preferences.items()
        ],
        "unknown_policy": unknown_policy,
        "candidates_removed_failed": removed_failed,
        "candidates_removed_unevaluable": removed_unevaluable,
        "candidates_kept": len(kept),
        "truth": (
            "Filters are enforced only against evidence that was actually retrieved; "
            "candidates that could not be judged are reported, never counted as passes."
        ),
    }
    result.setdefault("provenance", {})["lifestyle_filter_definitions"] = describe_filters()
    return result
