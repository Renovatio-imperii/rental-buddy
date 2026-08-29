"""Read-only rental recommendations backed by signed-rent underwriting evidence."""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import rent_db_path


@dataclass(frozen=True)
class RentalSearch:
    monthly_budget: float
    minimum_sqft: float
    bedrooms: int | None = None
    workplace: str = ""
    maximum_commute_minutes: int | None = None
    limit: int = 4
    # Optional geographic narrowing, applied before the ranking is cut to `limit`.
    # Filtering afterwards would only ever search the national top of the list,
    # which silently returns nothing for an area that does not rank nationally.
    near_latitude: float | None = None
    near_longitude: float | None = None
    near_radius_km: float = 3.0


def _readonly_connection(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(f"Rental intelligence database not found: {path}")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _period_label(value: str | None) -> str | None:
    text = str(value or "").strip()
    if len(text) != 4 or not text.isdigit():
        return None
    month = int(text[:2])
    if not 1 <= month <= 12:
        return None
    return f"20{text[2:]}-{text[:2]}"


def _period_rank(value: str | None) -> int | None:
    text = str(value or "").strip()
    if len(text) != 4 or not text.isdigit():
        return None
    month = int(text[:2])
    if not 1 <= month <= 12:
        return None
    return (2000 + int(text[2:])) * 12 + month


def _warnings(row: sqlite3.Row) -> list[str]:
    values: list[str] = []
    raw = str(row["warning_flags"] or "").strip()
    if raw:
        values.extend(part.strip() for part in raw.replace(";", ",").split(",") if part.strip())
    if row["manual_check_required"]:
        reason = str(row["manual_check_reason"] or "Manual verification required").strip()
        values.append(reason)
    return list(dict.fromkeys(values))


def _percentile_score(value: float, values: list[float], higher_is_better: bool = True) -> float:
    if not values:
        return 50.0
    ordered = sorted(values)
    if math.isclose(ordered[0], ordered[-1]):
        return 50.0
    position = sum(1 for item in ordered if item <= value) / len(ordered)
    score = position * 100.0
    return score if higher_is_better else 100.0 - score


def _load_rows(search: RentalSearch, database: Path) -> list[sqlite3.Row]:
    clauses = [
        "base_rent > 0",
        "exact_area_sqft >= ?",
        "base_rent <= ?",
        "rent_confidence_score > 0",
    ]
    parameters: list[Any] = [search.minimum_sqft, search.monthly_budget]
    if search.bedrooms is not None:
        clauses.append("bedrooms = ?")
        parameters.append(str(search.bedrooms))

    sql = f"""
        SELECT id, project, normalized_project, district, exact_area_sqm,
               exact_area_sqft, bedrooms, rental_band_label, size_family_label,
               conservative_rent, base_rent, optimistic_rent,
               rent_confidence_score, rent_confidence_grade,
               evidence_window_months, latest_lease_date, evidence_count,
               direct_evidence_count, outliers_removed_count, rent_spread_pct,
               bedroom_inference_status, manual_check_required,
               manual_check_reason, warning_flags, method
        FROM project_unit_rent_estimates
        WHERE {' AND '.join(clauses)}
        ORDER BY rent_confidence_score DESC, evidence_count DESC
        LIMIT 5000
    """
    with _readonly_connection(database) as connection:
        return list(connection.execute(sql, parameters))


def recommend(search: RentalSearch, database: Path | None = None) -> dict[str, Any]:
    if search.monthly_budget <= 0:
        raise ValueError("monthly_budget must be greater than zero")
    if search.minimum_sqft <= 0:
        raise ValueError("minimum_sqft must be greater than zero")
    if search.limit < 1 or search.limit > 20:
        raise ValueError("limit must be between 1 and 20")

    database = database or rent_db_path()
    rows = _load_rows(search, database)
    if not rows:
        return _payload(search, [], database, 0)

    period_ranks = [_period_rank(row["latest_lease_date"]) for row in rows]
    dataset_latest_rank = max((rank for rank in period_ranks if rank is not None), default=None)
    if dataset_latest_rank is not None:
        rows = [
            row for row in rows
            if (rank := _period_rank(row["latest_lease_date"])) is not None
            and dataset_latest_rank - rank <= 18
        ]
    if not rows:
        return _payload(search, [], database, 0)

    sqft_per_thousand_values = [
        float(row["exact_area_sqft"]) / float(row["base_rent"]) * 1000.0 for row in rows
    ]
    rent_psf_values = [float(row["base_rent"]) / float(row["exact_area_sqft"]) for row in rows]

    scored: list[tuple[float, sqlite3.Row, dict[str, float]]] = []
    for row in rows:
        area = float(row["exact_area_sqft"])
        expected = float(row["base_rent"])
        rent_psf = expected / area
        sqft_per_thousand = area / expected * 1000.0
        accuracy = float(row["rent_confidence_score"])
        evidence = min(float(row["evidence_count"] or 0) / 12.0, 1.0) * 100.0
        row_period_rank = _period_rank(row["latest_lease_date"])
        age_months = dataset_latest_rank - row_period_rank if dataset_latest_rank and row_period_rank else 18
        if age_months <= 3:
            recency = 100.0
        elif age_months <= 6:
            recency = 90.0
        elif age_months <= 12:
            recency = 75.0
        else:
            recency = 60.0
        space_value = _percentile_score(sqft_per_thousand, sqft_per_thousand_values)
        psf_value = _percentile_score(rent_psf, rent_psf_values, higher_is_better=False)
        high_rent = float(row["optimistic_rent"] or expected)
        safety = max(0.0, min(100.0, ((search.monthly_budget - high_rent) / search.monthly_budget + 0.1) * 500.0))

        score = accuracy * 0.35 + evidence * 0.15 + recency * 0.20 + space_value * 0.15 + psf_value * 0.10 + safety * 0.05
        if row["manual_check_required"]:
            score -= 8.0
        scored.append((score, row, {
            "rent_psf": rent_psf,
            "sqft_per_thousand": sqft_per_thousand,
        }))

    # Show one strong, representative unit profile per building.
    best_by_project: dict[str, tuple[float, sqlite3.Row, dict[str, float]]] = {}
    for item in scored:
        key = str(item[1]["normalized_project"] or item[1]["project"])
        if key not in best_by_project or item[0] > best_by_project[key][0]:
            best_by_project[key] = item

    if search.near_latitude is not None and search.near_longitude is not None:
        from .adapters import local_locations

        near = local_locations.projects_within(
            search.near_latitude, search.near_longitude, search.near_radius_km
        )
        # None means the snapshot could not be read: leave the ranking alone
        # rather than reporting an empty area.
        if near is not None:
            best_by_project = {
                key: item for key, item in best_by_project.items() if key in near
            }
            if not best_by_project:
                return _payload(search, [], database, 0)

    winners = sorted(best_by_project.values(), key=lambda item: item[0], reverse=True)[: search.limit]
    candidates = [_candidate(search, score, row, metrics) for score, row, metrics in winners]
    _attach_snapshot_locations(candidates)
    return _payload(search, candidates, database, len(best_by_project))


def _attach_snapshot_locations(candidates: list[dict[str, Any]]) -> None:
    """Attach coordinates from the packaged offline location snapshot.

    The snapshot is a local database, so this keeps the engine offline. A project
    the snapshot could not resolve is marked unresolved and stays off any map; if
    the snapshot itself is absent, the location is left unset so it reads as never
    checked rather than as a failed lookup.
    """
    from .adapters import local_locations

    for candidate in candidates:
        found = local_locations.lookup_project(candidate["normalized_building"])
        if found["status"] == "verified":
            candidate["location"] = {
                "status": "verified",
                "latitude": found["latitude"],
                "longitude": found["longitude"],
                "provider": found["provider"],
                "source": found["source"],
                "checked_at": found["checked_at"],
            }
        elif found.get("reason") not in {"snapshot_unavailable", "snapshot_unreadable"}:
            candidate["location"] = {
                "status": "unresolved",
                "provider": found["provider"],
                "reason": found["reason"],
                "checked_at": found["checked_at"],
            }


def _candidate(
    search: RentalSearch,
    score: float,
    row: sqlite3.Row,
    metrics: dict[str, float],
) -> dict[str, Any]:
    area = round(float(row["exact_area_sqft"]))
    low = round(float(row["conservative_rent"] or row["base_rent"]))
    expected = round(float(row["base_rent"]))
    high = round(float(row["optimistic_rent"] or row["base_rent"]))
    headroom = round(search.monthly_budget - expected)
    evidence_count = int(row["evidence_count"] or 0)
    warnings = _warnings(row)

    reasons = [
        f"About {area:,} sqft with an expected historical rent of S${expected:,} per month.",
        f"Approximately S${metrics['rent_psf']:.2f} per sqft per month and {metrics['sqft_per_thousand']:.0f} sqft per S$1,000 of rent.",
        f"{row['rent_confidence_grade']} confidence from {evidence_count} supporting signed-rent records; latest evidence {_period_label(row['latest_lease_date']) or 'date unresolved'}.",
    ]
    if headroom >= 0:
        reasons.insert(1, f"Expected rent is about S${headroom:,} below the stated monthly budget.")

    return {
        "candidate_id": f"rent-estimate-{row['id']}",
        "building": row["project"],
        "normalized_building": row["normalized_project"],
        "district": row["district"],
        "recommendation_score": round(max(0.0, min(100.0, score)), 1),
        "unit_profile": {
            "bedrooms": int(row["bedrooms"]) if str(row["bedrooms"] or "").isdigit() else row["bedrooms"],
            "size_sqft": area,
            "size_sqm": round(float(row["exact_area_sqm"]), 1),
            "rental_size_band": row["rental_band_label"],
            "size_family": row["size_family_label"],
        },
        "rental_evidence": {
            "fair_rent_low": low,
            "fair_rent_expected": expected,
            "fair_rent_high": high,
            "rent_psf_expected": round(metrics["rent_psf"], 2),
            "sqft_per_1000_rent": round(metrics["sqft_per_thousand"]),
            "budget_headroom": headroom,
            "confidence_score": int(row["rent_confidence_score"]),
            "confidence_grade": row["rent_confidence_grade"],
            "evidence_count": evidence_count,
            "direct_evidence_count": int(row["direct_evidence_count"] or 0),
            "latest_contract_month": _period_label(row["latest_lease_date"]),
            "evidence_window_months": row["evidence_window_months"],
            "method": row["method"],
            "source_type": "historical_signed_rent_underwriting",
        },
        "commute": {
            "status": "not_enriched",
            "workplace": search.workplace or None,
            "maximum_minutes": search.maximum_commute_minutes,
            "minutes": None,
            "mode": None,
            "source": None,
        },
        "nearby": {
            "status": "not_enriched",
            "bus_stops": [],
            "mrt_stations": [],
            "groceries": [],
            "schools": [],
        },
        "availability": {
            "status": "not_checked",
            "active_listing_count": None,
            "checked_at": None,
            "source": None,
        },
        "reasons": reasons,
        "warnings": warnings,
    }


def _payload(search: RentalSearch, candidates: list[dict[str, Any]], database: Path, matched_projects: int) -> dict[str, Any]:
    return {
        "schema_version": "rental-buddy-result-1.0",
        "request": {
            "monthly_budget": round(search.monthly_budget, 2),
            "minimum_sqft": round(search.minimum_sqft, 2),
            "bedrooms": search.bedrooms,
            "workplace": search.workplace or None,
            "maximum_commute_minutes": search.maximum_commute_minutes,
        },
        "summary": {
            "matched_projects_before_limit": matched_projects,
            "returned_candidates": len(candidates),
            "rent_truth": "historical signed-rent underwriting",
            "availability_truth": "unverified until a live-listing adapter succeeds",
            "commute_truth": "unverified until a routing adapter succeeds",
        },
        "candidates": candidates,
        "provenance": {
            "runtime_database": database.name,
            "estimate_table": "project_unit_rent_estimates",
            "important_caveat": "A building/unit profile recommendation is not proof of an active listing.",
        },
    }


def database_stats(database: Path | None = None) -> dict[str, Any]:
    database = database or rent_db_path()
    with _readonly_connection(database) as connection:
        estimates, projects = connection.execute(
            "SELECT COUNT(*), COUNT(DISTINCT normalized_project) FROM project_unit_rent_estimates"
        ).fetchone()
        rows = connection.execute(
            "SELECT latest_lease_date FROM project_unit_rent_estimates WHERE latest_lease_date IS NOT NULL"
        ).fetchall()
        run = connection.execute(
            "SELECT run_finished_at, source_rental_db, notes FROM rent_estimate_run_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    periods = [(_period_label(row[0]), row[0]) for row in rows]
    latest = max((item for item in periods if item[0]), default=(None, None))[0]
    return {
        "estimate_rows": estimates,
        "projects": projects,
        "latest_contract_month": latest,
        "built_at": run[0] if run else None,
        "source": "precomputed from historical signed rentals and exact-size unit archetypes",
    }
