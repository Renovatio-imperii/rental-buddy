#!/usr/bin/env python3
"""
Build V2 of the precomputed Singapore property rent-underwriting database.

Inputs:
- comprehensive URA rental database
- comprehensive URA sales database

Output:
- a separate SQLite database for the screener/report builder to query later
"""

import argparse
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


DEFAULT_RENTAL_DB = "outputs/current_rental_database/ura_rentals_current_comprehensive.db"
DEFAULT_SALES_DB = "outputs/current_sales_database/ura_sales_current_comprehensive.db"
DEFAULT_OUTPUT_DB = "outputs/current_underwriting_database/property_rent_underwriting_v2.db"

LANDED_TYPES = {
    "Terrace",
    "Semi-detached",
    "Detached",
    "Strata Terrace",
    "Strata Semi-detached",
    "Strata Detached",
}


def normalize_project(value):
    if value is None:
        return ""
    text = str(value).upper().strip()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_bedroom(value):
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    text = text.replace("bedroom", "").replace("bedrooms", "")
    text = text.replace("bed", "").replace("br", "")
    text = text.strip()
    try:
        return str(int(float(text)))
    except Exception:
        return None


def mmyy_to_months(value):
    if value is None:
        return None
    text = str(value).strip()
    if len(text) != 4 or not text.isdigit():
        return None
    month = int(text[:2])
    year = 2000 + int(text[2:])
    if month < 1 or month > 12:
        return None
    return year * 12 + month


def months_to_mmyy(months):
    year = months // 12
    month = months % 12
    if month == 0:
        month = 12
        year -= 1
    return f"{month:02d}{year % 100:02d}"


def parse_area_band(value):
    if value is None:
        return None
    text = str(value).strip().replace(" ", "")
    if not text:
        return None
    if text.startswith(">"):
        amount = safe_float(text[1:])
        if amount is None:
            return None
        return (amount, None, f">{int(amount)}")
    if "-" in text:
        left, right = text.split("-", 1)
        low = safe_float(left)
        high = safe_float(right)
        if low is None or high is None:
            return None
        return (low, high, f"{int(low)}-{int(high)}")
    amount = safe_float(text)
    if amount is None:
        return None
    return (amount, amount, f"{int(amount)}")


def band_for_exact_area(area_sqm, rental_band_labels):
    if area_sqm is None:
        return None
    parsed = []
    for label in rental_band_labels:
        band = parse_area_band(label)
        if band:
            parsed.append(band)
    for low, high, label in parsed:
        if high is None:
            if area_sqm >= low:
                return (low, high, label)
        elif low <= area_sqm < high:
            return (low, high, label)
    # Boundary fallback: URA sale sizes sometimes land exactly at the upper edge.
    for low, high, label in parsed:
        if high is not None and math.isclose(area_sqm, high):
            return (low, high, label)
    return None


def safe_float(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except Exception:
        return None


def median(values):
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    if n % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2.0


def average(values):
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


def quantile(values, q):
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    q = max(0.0, min(1.0, q))
    position = q * (len(vals) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return vals[int(position)]
    weight = position - lower
    return vals[lower] * (1 - weight) + vals[upper] * weight


def pct_spread(values):
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 2:
        return 0.0
    med = median(vals)
    if not med:
        return 0.0
    return ((max(vals) - min(vals)) / med) * 100.0


def clean_rents(rents):
    vals = sorted(float(v) for v in rents if v is not None)
    if len(vals) < 5:
        return vals, []
    med = median(vals)
    if not med:
        return vals, []

    lower = med * 0.75
    upper = med * 1.25
    kept = [v for v in vals if lower <= v <= upper]
    removed = [v for v in vals if v < lower or v > upper]

    # If the simple rule removes too much, fall back to IQR for larger samples.
    if len(kept) < 3 and len(vals) >= 10:
        q1 = quantile(vals, 0.25)
        q3 = quantile(vals, 0.75)
        iqr = q3 - q1
        iqr_lower = q1 - 1.5 * iqr
        iqr_upper = q3 + 1.5 * iqr
        kept = [v for v in vals if iqr_lower <= v <= iqr_upper]
        removed = [v for v in vals if v < iqr_lower or v > iqr_upper]

    if len(kept) < 3:
        return vals, []
    return kept, removed


def densest_rent_cluster(rents):
    vals = sorted(float(v) for v in rents if v is not None)
    if len(vals) < 6:
        return vals, [], []

    med = median(vals)
    width = max(300.0, med * 0.08)
    best_start = 0
    best_end = 0
    best_count = -1
    best_span = None

    end = 0
    for start in range(len(vals)):
        while end + 1 < len(vals) and vals[end + 1] - vals[start] <= width:
            end += 1
        count = end - start + 1
        span = vals[end] - vals[start]
        if count > best_count or (count == best_count and (best_span is None or span < best_span)):
            best_start = start
            best_end = end
            best_count = count
            best_span = span

    core = vals[best_start : best_end + 1]
    if len(core) < max(4, math.ceil(len(vals) * 0.35)):
        return vals, [], []

    core_low = min(core)
    core_high = max(core)
    tolerance = max(250.0, med * 0.07)
    base_outliers = [v for v in vals if v < core_low - tolerance or v > core_high + tolerance]
    support = [v for v in vals if v not in base_outliers]
    return core, support, base_outliers


def same_band_size_families(archetypes):
    grouped = defaultdict(list)
    for a in archetypes:
        if a["rental_band_label"]:
            grouped[(a["normalized_project"], a["rental_band_label"])].append(a["exact_area_sqm"])

    families = {}
    for key, values in grouped.items():
        sizes = sorted(set(values))
        if not sizes:
            families[key] = []
            continue
        current = [sizes[0]]
        groups = []
        for size in sizes[1:]:
            gap = size - current[-1]
            if gap <= 2.0:
                current.append(size)
            else:
                groups.append(current)
                current = [size]
        groups.append(current)
        families[key] = groups
    return families


def size_family_info(norm, band_label, area, families_by_project_band):
    groups = families_by_project_band.get((norm, band_label), [])
    if not groups:
        return {
            "family_index": 0,
            "family_count": 1,
            "family_label": "family_1",
            "family_percentile": 0.5,
            "layout_jump_flag": 0,
        }

    chosen_idx = 0
    for idx, group in enumerate(groups):
        if area in group:
            chosen_idx = idx
            break
    else:
        chosen_idx = min(range(len(groups)), key=lambda i: min(abs(area - s) for s in groups[i]))

    family = groups[chosen_idx]
    label = f"{int(round(min(family)))}-{int(round(max(family)))}sqm"
    family_count = len(groups)
    family_percentile = 0.5 if family_count == 1 else chosen_idx / (family_count - 1)
    layout_jump_flag = 0
    if family_count > 1:
        if chosen_idx > 0:
            prev_gap = min(family) - max(groups[chosen_idx - 1])
            if prev_gap >= 3.0:
                layout_jump_flag = 1
        if chosen_idx < family_count - 1:
            next_gap = min(groups[chosen_idx + 1]) - max(family)
            if next_gap >= 3.0:
                layout_jump_flag = 1

    return {
        "family_index": chosen_idx,
        "family_count": family_count,
        "family_label": label,
        "family_percentile": family_percentile,
        "layout_jump_flag": layout_jump_flag,
    }


def confidence_grade(score):
    if score >= 95:
        return "A+"
    if score >= 90:
        return "A"
    if score >= 85:
        return "A-"
    if score >= 80:
        return "B+"
    if score >= 75:
        return "B"
    if score >= 70:
        return "B-"
    if score >= 65:
        return "C+"
    if score >= 60:
        return "C"
    if score >= 50:
        return "D"
    return "Manual Check"


def recency_points(window):
    if window <= 3:
        return 15
    if window <= 6:
        return 12
    if window <= 12:
        return 8
    if window <= 18:
        return 4
    if window <= 24:
        return 1
    return 0


def count_points(count):
    if count >= 10:
        return 15
    if count >= 5:
        return 12
    if count >= 3:
        return 8
    if count == 2:
        return 5
    if count == 1:
        return 3
    return 0


def spread_points(spread):
    if spread <= 8:
        return 10
    if spread <= 15:
        return 6
    if spread <= 25:
        return 2
    return 0


def choose_window(comps):
    if not comps:
        return None, []
    latest = max(c["lease_months"] for c in comps if c["lease_months"] is not None)
    thresholds = [
        (3, 2),
        (6, 2),
        (12, 2),
        (18, 1),
        (24, 1),
    ]
    for months, minimum in thresholds:
        selected = [c for c in comps if latest - c["lease_months"] <= months - 1]
        if len(selected) >= minimum:
            return months, selected
    return None, []


def create_schema(conn):
    conn.executescript(
        """
        DROP TABLE IF EXISTS project_rental_bands;
        DROP TABLE IF EXISTS project_unit_archetypes;
        DROP TABLE IF EXISTS project_unit_rent_estimates;
        DROP TABLE IF EXISTS rent_estimate_evidence;
        DROP TABLE IF EXISTS rent_estimate_run_log;

        CREATE TABLE project_rental_bands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT,
            normalized_project TEXT,
            district TEXT,
            bedrooms TEXT,
            rental_band_label TEXT,
            band_min_sqm REAL,
            band_max_sqm REAL,
            rental_count INTEGER,
            latest_lease_date TEXT,
            first_lease_date TEXT,
            median_rent REAL,
            avg_rent REAL,
            merge_sources TEXT
        );

        CREATE TABLE project_unit_archetypes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT,
            normalized_project TEXT,
            district TEXT,
            street TEXT,
            property_type TEXT,
            tenure TEXT,
            exact_area_sqm REAL,
            exact_area_sqft REAL,
            rental_band_min_sqm REAL,
            rental_band_max_sqm REAL,
            rental_band_label TEXT,
            sale_count INTEGER,
            latest_sale_date TEXT,
            first_sale_date TEXT,
            median_sale_price REAL,
            latest_sale_price REAL,
            median_psf REAL,
            bedroom_inference_status TEXT,
            inferred_bedrooms TEXT,
            possible_bedrooms TEXT,
            bedroom_conflict_flag INTEGER DEFAULT 0,
            source_sales_database TEXT,
            created_at TEXT
        );

        CREATE TABLE project_unit_rent_estimates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            archetype_id INTEGER,
            project TEXT,
            normalized_project TEXT,
            district TEXT,
            exact_area_sqm REAL,
            exact_area_sqft REAL,
            bedrooms TEXT,
            rental_band_label TEXT,
            rental_band_min_sqm REAL,
            rental_band_max_sqm REAL,
            size_family_label TEXT,
            size_family_index INTEGER,
            size_family_count INTEGER,
            layout_jump_flag INTEGER,
            rent_cluster_label TEXT,
            base_cluster_count INTEGER,
            base_cluster_median REAL,
            conservative_rent REAL,
            base_rent REAL,
            optimistic_rent REAL,
            screening_rent REAL,
            conservative_confidence_score INTEGER,
            base_confidence_score INTEGER,
            optimistic_confidence_score INTEGER,
            rent_confidence_score INTEGER,
            rent_confidence_grade TEXT,
            deal_ranking_rent_source TEXT,
            evidence_window_months INTEGER,
            latest_lease_date TEXT,
            evidence_count INTEGER,
            direct_evidence_count INTEGER,
            older_evidence_count INTEGER,
            outliers_removed_count INTEGER,
            rent_spread_pct REAL,
            bedroom_inference_status TEXT,
            manual_check_required INTEGER,
            manual_check_reason TEXT,
            warning_flags TEXT,
            method TEXT,
            method_notes TEXT,
            source_rental_database TEXT,
            source_sales_database TEXT,
            created_at TEXT
        );

        CREATE TABLE rent_estimate_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rent_estimate_id INTEGER,
            project TEXT,
            bedrooms TEXT,
            rental_band_label TEXT,
            leaseDate TEXT,
            rent REAL,
            areaSqm TEXT,
            included_in_conservative INTEGER,
            included_in_base INTEGER,
            included_in_optimistic INTEGER,
            excluded INTEGER,
            exclusion_reason TEXT,
            merge_source TEXT
        );

        CREATE TABLE rent_estimate_run_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_started_at TEXT,
            run_finished_at TEXT,
            source_rental_db TEXT,
            source_sales_db TEXT,
            rental_bands_created INTEGER,
            unit_archetypes_created INTEGER,
            rent_estimates_created INTEGER,
            manual_check_count INTEGER,
            high_confidence_count INTEGER,
            medium_confidence_count INTEGER,
            low_confidence_count INTEGER,
            notes TEXT
        );
        """
    )


def load_rentals(rental_db):
    conn = sqlite3.connect(rental_db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT project, district, areaSqm, rent, leaseDate, noOfBedRoom, merge_source
        FROM raw_rentals
        WHERE project IS NOT NULL
          AND areaSqm IS NOT NULL
          AND rent IS NOT NULL
          AND leaseDate IS NOT NULL
        """
    ).fetchall()
    conn.close()

    rentals = []
    bands_by_project = defaultdict(set)
    bedroom_counts_by_project_band = defaultdict(Counter)
    rental_band_groups = defaultdict(list)

    for row in rows:
        band = parse_area_band(row["areaSqm"])
        if not band:
            continue
        low, high, label = band
        bedroom = normalize_bedroom(row["noOfBedRoom"])
        if bedroom is None:
            continue
        rent = safe_float(row["rent"])
        lease_months = mmyy_to_months(row["leaseDate"])
        if rent is None or lease_months is None:
            continue
        project = row["project"]
        norm = normalize_project(project)
        record = {
            "project": project,
            "normalized_project": norm,
            "district": row["district"],
            "band_label": label,
            "band_min": low,
            "band_max": high,
            "bedrooms": bedroom,
            "rent": rent,
            "leaseDate": row["leaseDate"],
            "lease_months": lease_months,
            "areaSqm": row["areaSqm"],
            "merge_source": row["merge_source"],
        }
        rentals.append(record)
        bands_by_project[norm].add(label)
        bedroom_counts_by_project_band[(norm, label)][bedroom] += 1
        rental_band_groups[(norm, bedroom, label)].append(record)

    return rentals, bands_by_project, bedroom_counts_by_project_band, rental_band_groups


def load_sales_archetypes(sales_db, bands_by_project):
    conn = sqlite3.connect(sales_db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT project, district, street, propertyType, tenure, area,
               contractDate, price
        FROM raw_transactions
        WHERE area IS NOT NULL
          AND project IS NOT NULL
          AND (propertyType IS NULL OR propertyType NOT IN (
                'Terrace', 'Semi-detached', 'Detached',
                'Strata Terrace', 'Strata Semi-detached', 'Strata Detached'
          ))
        """
    ).fetchall()
    conn.close()

    grouped = defaultdict(list)
    for row in rows:
        area = safe_float(row["area"])
        price = safe_float(row["price"])
        date_months = mmyy_to_months(row["contractDate"])
        if area is None or price is None or date_months is None:
            continue
        norm = normalize_project(row["project"])
        key = (
            norm,
            row["project"],
            row["district"],
            row["street"],
            row["propertyType"],
            row["tenure"],
            area,
        )
        grouped[key].append(
            {
                "price": price,
                "date": row["contractDate"],
                "date_months": date_months,
            }
        )

    archetypes = []
    for key, sales in grouped.items():
        norm, project, district, street, property_type, tenure, area = key
        band = band_for_exact_area(area, bands_by_project.get(norm, set()))
        if not band:
            band_min, band_max, band_label = None, None, None
        else:
            band_min, band_max, band_label = band
        prices = [s["price"] for s in sales]
        latest_sale = max(sales, key=lambda s: s["date_months"])
        first_sale = min(sales, key=lambda s: s["date_months"])
        area_sqft = area * 10.7639
        psfs = [p / area_sqft for p in prices if area_sqft]
        archetypes.append(
            {
                "normalized_project": norm,
                "project": project,
                "district": district,
                "street": street,
                "property_type": property_type,
                "tenure": tenure,
                "exact_area_sqm": area,
                "exact_area_sqft": area_sqft,
                "rental_band_min_sqm": band_min,
                "rental_band_max_sqm": band_max,
                "rental_band_label": band_label,
                "sale_count": len(sales),
                "latest_sale_date": latest_sale["date"],
                "first_sale_date": first_sale["date"],
                "median_sale_price": median(prices),
                "latest_sale_price": latest_sale["price"],
                "median_psf": median(psfs),
            }
        )

    return archetypes


def bedroom_inference(norm, band_label, bedroom_counts):
    if not band_label:
        return "NO_RENTAL_BAND", None, "", 1
    counts = bedroom_counts.get((norm, band_label), Counter())
    if not counts:
        return "BEDROOM_UNKNOWN", None, "", 1
    possible = sorted(counts.keys(), key=lambda b: int(b) if b.isdigit() else 99)
    if len(possible) == 1:
        return "UNAMBIGUOUS_FROM_RENTAL_BAND", possible[0], ",".join(possible), 0
    total = sum(counts.values())
    bedroom, count = counts.most_common(1)[0]
    if total and count / total >= 0.90:
        return "DOMINANT_BEDROOM_INFERRED", bedroom, ",".join(possible), 1
    return "BEDROOM_AMBIGUOUS_IN_SIZE_BAND", None, ",".join(possible), 1


def same_band_archetype_sizes(archetypes):
    sizes = defaultdict(list)
    for a in archetypes:
        if a["rental_band_label"]:
            sizes[(a["normalized_project"], a["rental_band_label"])].append(a["exact_area_sqm"])
    return {key: sorted(set(vals)) for key, vals in sizes.items()}


def allocation_percentile(norm, band_label, area, sizes_by_project_band):
    sizes = sizes_by_project_band.get((norm, band_label), [])
    if len(sizes) <= 1:
        return 0.5, True
    try:
        index = sizes.index(area)
    except ValueError:
        closest = min(range(len(sizes)), key=lambda i: abs(sizes[i] - area))
        index = closest
    return index / (len(sizes) - 1), True


def estimate_for_archetype(archetype, bedrooms, status, rental_band_groups, families_by_project_band):
    norm = archetype["normalized_project"]
    band_label = archetype["rental_band_label"]
    warnings = []
    manual_reasons = []

    if not band_label:
        warnings.append("NO_RENTAL_BAND")
        manual_reasons.append("Sale size could not be mapped to a URA rental size band.")
        return empty_estimate(warnings, manual_reasons, status)

    if bedrooms is None:
        warnings.append(status)
        manual_reasons.append("Bedroom count is ambiguous or unknown for this sale size band.")
        # Use no direct rent estimate for an unknown bedroom scenario in V1.
        return empty_estimate(warnings, manual_reasons, status)

    comps = rental_band_groups.get((norm, bedrooms, band_label), [])
    window, selected = choose_window(comps)
    if not selected:
        warnings.append("NO_DIRECT_RENT_EVIDENCE")
        manual_reasons.append("No same-project, same-bedroom, same-size-band rental evidence found within 24 months.")
        return empty_estimate(warnings, manual_reasons, status)

    latest_months = max(c["lease_months"] for c in selected)
    latest_lease_date = months_to_mmyy(latest_months)
    rents = [c["rent"] for c in selected]
    raw_spread = pct_spread(rents)
    cleaned, removed = clean_rents(rents)
    if removed:
        warnings.append("OUTLIERS_REMOVED")
    if len(selected) < 3:
        warnings.append("LOW_COMP_COUNT")
    if window and window > 12:
        warnings.append("OLD_EVIDENCE_USED")
    if raw_spread > 25:
        warnings.append("WIDE_RENT_SPREAD")

    core_cluster, support_pool, cluster_outliers = densest_rent_cluster(cleaned)
    if core_cluster and cluster_outliers:
        warnings.append("OUTSIDE_BASE_CLUSTER_EXCLUDED")
        removed = sorted(set(removed + cluster_outliers))

    base_pool = core_cluster or cleaned
    support_pool = support_pool or cleaned
    cleaned_median = median(support_pool)
    cleaned_average = average(support_pool)
    core_median = median(base_pool)
    cluster_base = core_median if core_median is not None else cleaned_median

    family = size_family_info(norm, band_label, archetype["exact_area_sqm"], families_by_project_band)
    p = family["family_percentile"]
    allocation_possible = family["family_count"] > 1
    if family["layout_jump_flag"]:
        warnings.append("POSSIBLE_LAYOUT_JUMP")

    if allocation_possible and len(support_pool) >= 3:
        lower_support = [v for v in support_pool if v <= cluster_base]
        upper_support = [v for v in support_pool if v >= cluster_base]
        reasonable_highs = [
            v for v in cleaned
            if v >= cluster_base and v <= cluster_base * 1.16
        ]

        lower_anchor = quantile(lower_support or support_pool, 0.35)
        reasonable_highs = [
            v for v in cleaned
            if v >= cluster_base and v <= cluster_base * 1.16
        ]
        if family["layout_jump_flag"] and p >= 0.80 and reasonable_highs:
            upper_anchor = quantile(reasonable_highs, 0.75)
        else:
            upper_anchor = quantile(upper_support or support_pool, 0.70)
        base_premium_room = max(0.0, (upper_anchor or cluster_base) - cluster_base)

        conservative = (1 - p) * lower_anchor + p * cluster_base
        base = cluster_base + (p * 0.65 * base_premium_room)
        if p >= 0.80 and family["layout_jump_flag"] and reasonable_highs:
            optimistic_anchor = quantile(reasonable_highs, 0.90)
        else:
            optimistic_anchor = quantile(upper_support or support_pool, 0.80)
        optimistic = (1 - p) * quantile(base_pool, 0.75) + p * optimistic_anchor
        method = "same_project_bedroom_band_size_family_cluster_v2"
    else:
        conservative = quantile(support_pool, 0.35)
        base = cluster_base
        optimistic = quantile(support_pool, 0.80)
        method = "same_project_bedroom_band_cluster_estimate_v2"

    score, score_notes = score_estimate(
        status=status,
        evidence_count=len(selected),
        window=window,
        spread=raw_spread,
        outliers_removed=len(removed),
        allocation_possible=allocation_possible,
    )
    grade = confidence_grade(score)

    if score < 60:
        manual_reasons.append("Rent confidence is low; manual rent verification recommended.")
    if status in {"BEDROOM_AMBIGUOUS_IN_SIZE_BAND", "BEDROOM_UNKNOWN", "NO_RENTAL_BAND"}:
        manual_reasons.append("Bedroom count should be manually verified.")

    screening_source = "base_rent" if score >= 70 and status not in {"DOMINANT_BEDROOM_INFERRED"} else "conservative_rent"
    screening_rent = base if screening_source == "base_rent" else conservative

    method_notes = {
        "score_notes": score_notes,
        "support_median": cleaned_median,
        "support_average": cleaned_average,
        "core_cluster_median": core_median,
        "size_family_percentile": round(p, 3),
        "size_family_label": family["family_label"],
        "size_family_index": family["family_index"],
        "size_family_count": family["family_count"],
        "layout_jump_flag": family["layout_jump_flag"],
        "core_cluster": base_pool,
        "support_pool": support_pool,
        "selected_window_months": window,
        "selected_comp_count": len(selected),
        "outliers_removed": removed,
    }

    return {
        "conservative_rent": round(conservative, 2) if conservative is not None else None,
        "base_rent": round(base, 2) if base is not None else None,
        "optimistic_rent": round(optimistic, 2) if optimistic is not None else None,
        "screening_rent": round(screening_rent, 2) if screening_rent is not None else None,
        "conservative_confidence_score": max(0, score - 5),
        "base_confidence_score": score,
        "optimistic_confidence_score": max(0, score - 10),
        "rent_confidence_score": score,
        "rent_confidence_grade": grade,
        "size_family_label": family["family_label"],
        "size_family_index": family["family_index"],
        "size_family_count": family["family_count"],
        "layout_jump_flag": family["layout_jump_flag"],
        "rent_cluster_label": f"{int(min(base_pool))}-{int(max(base_pool))}" if base_pool else None,
        "base_cluster_count": len(base_pool),
        "base_cluster_median": round(core_median, 2) if core_median is not None else None,
        "deal_ranking_rent_source": screening_source,
        "evidence_window_months": window,
        "latest_lease_date": latest_lease_date,
        "evidence_count": len(selected),
        "direct_evidence_count": len(selected),
        "older_evidence_count": 0,
        "outliers_removed_count": len(removed),
        "rent_spread_pct": round(raw_spread, 2),
        "manual_check_required": 1 if manual_reasons else 0,
        "manual_check_reason": " | ".join(dict.fromkeys(manual_reasons)),
        "warning_flags": ",".join(sorted(set(warnings))),
        "method": method,
        "method_notes": json.dumps(method_notes, sort_keys=True),
        "selected_comps": selected,
        "removed_rents": set(removed),
    }


def empty_estimate(warnings, manual_reasons, status):
    score = 20 if status not in {"NO_RENTAL_BAND"} else 5
    return {
        "conservative_rent": None,
        "base_rent": None,
        "optimistic_rent": None,
        "screening_rent": None,
        "conservative_confidence_score": score,
        "base_confidence_score": score,
        "optimistic_confidence_score": score,
        "rent_confidence_score": score,
        "rent_confidence_grade": confidence_grade(score),
        "size_family_label": None,
        "size_family_index": None,
        "size_family_count": None,
        "layout_jump_flag": 0,
        "rent_cluster_label": None,
        "base_cluster_count": 0,
        "base_cluster_median": None,
        "deal_ranking_rent_source": "none",
        "evidence_window_months": None,
        "latest_lease_date": None,
        "evidence_count": 0,
        "direct_evidence_count": 0,
        "older_evidence_count": 0,
        "outliers_removed_count": 0,
        "rent_spread_pct": None,
        "manual_check_required": 1,
        "manual_check_reason": " | ".join(dict.fromkeys(manual_reasons)),
        "warning_flags": ",".join(sorted(set(warnings))),
        "method": "no_direct_estimate_v2",
        "method_notes": "{}",
        "selected_comps": [],
        "removed_rents": set(),
    }


def score_estimate(status, evidence_count, window, spread, outliers_removed, allocation_possible):
    notes = []
    score = 0

    score += 20
    notes.append("same project evidence")

    if status == "UNAMBIGUOUS_FROM_RENTAL_BAND":
        score += 20
        notes.append("bedroom inferred cleanly from rental band")
    elif status == "DOMINANT_BEDROOM_INFERRED":
        score += 15
        notes.append("dominant bedroom inferred with conflict warning")
    elif status == "BEDROOM_AMBIGUOUS_IN_SIZE_BAND":
        score += 8
        notes.append("bedroom ambiguous in size band")
    else:
        score += 0
        notes.append("bedroom unknown")

    score += 15
    notes.append("same rental size band")

    rp = recency_points(window or 99)
    score += rp
    notes.append(f"recency points {rp}")

    cp = count_points(evidence_count)
    score += cp
    notes.append(f"comp count points {cp}")

    sp = spread_points(spread or 0)
    score += sp
    notes.append(f"spread points {sp}")

    if allocation_possible:
        allocation_points = 5 if outliers_removed == 0 else 3
    else:
        allocation_points = 0
    score += allocation_points
    notes.append(f"allocation/outlier points {allocation_points}")

    if outliers_removed:
        notes.append(f"{outliers_removed} outlier(s) removed")

    return max(0, min(100, int(round(score)))), notes


def insert_rental_bands(conn, rentals):
    grouped = defaultdict(list)
    for r in rentals:
        grouped[(r["normalized_project"], r["project"], r["district"], r["bedrooms"], r["band_label"], r["band_min"], r["band_max"])].append(r)

    for key, rows in grouped.items():
        norm, project, district, bedrooms, label, low, high = key
        rents = [r["rent"] for r in rows]
        latest = max(rows, key=lambda r: r["lease_months"])
        first = min(rows, key=lambda r: r["lease_months"])
        sources = sorted({r["merge_source"] for r in rows if r["merge_source"]})
        conn.execute(
            """
            INSERT INTO project_rental_bands
            (project, normalized_project, district, bedrooms, rental_band_label,
             band_min_sqm, band_max_sqm, rental_count, latest_lease_date,
             first_lease_date, median_rent, avg_rent, merge_sources)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project,
                norm,
                district,
                bedrooms,
                label,
                low,
                high,
                len(rows),
                latest["leaseDate"],
                first["leaseDate"],
                median(rents),
                average(rents),
                ",".join(sources),
            ),
        )
    conn.commit()
    return len(grouped)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rental-db", default=DEFAULT_RENTAL_DB)
    parser.add_argument("--sales-db", default=DEFAULT_SALES_DB)
    parser.add_argument("--output-db", default=DEFAULT_OUTPUT_DB)
    args = parser.parse_args()

    started = datetime.now().isoformat()
    output_path = Path(args.output_db)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    conn = sqlite3.connect(output_path)
    create_schema(conn)

    rentals, bands_by_project, bedroom_counts_by_project_band, rental_band_groups = load_rentals(args.rental_db)
    rental_band_count = insert_rental_bands(conn, rentals)

    archetypes = load_sales_archetypes(args.sales_db, bands_by_project)
    families_by_project_band = same_band_size_families(archetypes)
    now = datetime.now().isoformat()

    archetype_ids = []
    for a in archetypes:
        status, inferred_bedroom, possible_bedrooms, conflict = bedroom_inference(
            a["normalized_project"],
            a["rental_band_label"],
            bedroom_counts_by_project_band,
        )
        a["bedroom_inference_status"] = status
        a["inferred_bedrooms"] = inferred_bedroom
        a["possible_bedrooms"] = possible_bedrooms
        a["bedroom_conflict_flag"] = conflict
        cursor = conn.execute(
            """
            INSERT INTO project_unit_archetypes
            (project, normalized_project, district, street, property_type, tenure,
             exact_area_sqm, exact_area_sqft, rental_band_min_sqm, rental_band_max_sqm,
             rental_band_label, sale_count, latest_sale_date, first_sale_date,
             median_sale_price, latest_sale_price, median_psf, bedroom_inference_status,
             inferred_bedrooms, possible_bedrooms, bedroom_conflict_flag,
             source_sales_database, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                a["project"],
                a["normalized_project"],
                a["district"],
                a["street"],
                a["property_type"],
                a["tenure"],
                a["exact_area_sqm"],
                a["exact_area_sqft"],
                a["rental_band_min_sqm"],
                a["rental_band_max_sqm"],
                a["rental_band_label"],
                a["sale_count"],
                a["latest_sale_date"],
                a["first_sale_date"],
                a["median_sale_price"],
                a["latest_sale_price"],
                a["median_psf"],
                status,
                inferred_bedroom,
                possible_bedrooms,
                conflict,
                args.sales_db,
                now,
            ),
        )
        archetype_ids.append(cursor.lastrowid)
    conn.commit()

    estimate_count = 0
    manual_count = 0
    high_count = 0
    medium_count = 0
    low_count = 0

    for archetype_id, a in zip(archetype_ids, archetypes):
        bedrooms_to_estimate = []
        if a["inferred_bedrooms"]:
            bedrooms_to_estimate = [a["inferred_bedrooms"]]
        elif a["possible_bedrooms"]:
            bedrooms_to_estimate = a["possible_bedrooms"].split(",")
        else:
            bedrooms_to_estimate = [None]

        for bedrooms in bedrooms_to_estimate:
            estimate = estimate_for_archetype(
                a,
                bedrooms,
                a["bedroom_inference_status"],
                rental_band_groups,
                families_by_project_band,
            )
            if a["bedroom_inference_status"] == "BEDROOM_AMBIGUOUS_IN_SIZE_BAND":
                estimate["manual_check_required"] = 1
                existing = estimate["manual_check_reason"]
                extra = "Bedroom ambiguous; scenario estimate only."
                estimate["manual_check_reason"] = f"{existing} | {extra}" if existing else extra
                flags = set(filter(None, estimate["warning_flags"].split(",")))
                flags.add("BEDROOM_AMBIGUOUS_IN_SIZE_BAND")
                flags.add("MANUAL_BEDROOM_CHECK_REQUIRED")
                estimate["warning_flags"] = ",".join(sorted(flags))
                estimate["deal_ranking_rent_source"] = "conservative_rent"
                estimate["screening_rent"] = estimate["conservative_rent"]

            cursor = conn.execute(
                """
                INSERT INTO project_unit_rent_estimates
                (archetype_id, project, normalized_project, district, exact_area_sqm,
                 exact_area_sqft, bedrooms, rental_band_label, rental_band_min_sqm,
                 rental_band_max_sqm, size_family_label, size_family_index,
                 size_family_count, layout_jump_flag, rent_cluster_label,
                 base_cluster_count, base_cluster_median, conservative_rent,
                 base_rent, optimistic_rent, screening_rent,
                 conservative_confidence_score, base_confidence_score,
                 optimistic_confidence_score, rent_confidence_score, rent_confidence_grade,
                 deal_ranking_rent_source, evidence_window_months, latest_lease_date,
                 evidence_count, direct_evidence_count, older_evidence_count,
                 outliers_removed_count, rent_spread_pct, bedroom_inference_status,
                 manual_check_required, manual_check_reason, warning_flags, method,
                 method_notes, source_rental_database, source_sales_database, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    archetype_id,
                    a["project"],
                    a["normalized_project"],
                    a["district"],
                    a["exact_area_sqm"],
                    a["exact_area_sqft"],
                    bedrooms,
                    a["rental_band_label"],
                    a["rental_band_min_sqm"],
                    a["rental_band_max_sqm"],
                    estimate["size_family_label"],
                    estimate["size_family_index"],
                    estimate["size_family_count"],
                    estimate["layout_jump_flag"],
                    estimate["rent_cluster_label"],
                    estimate["base_cluster_count"],
                    estimate["base_cluster_median"],
                    estimate["conservative_rent"],
                    estimate["base_rent"],
                    estimate["optimistic_rent"],
                    estimate["screening_rent"],
                    estimate["conservative_confidence_score"],
                    estimate["base_confidence_score"],
                    estimate["optimistic_confidence_score"],
                    estimate["rent_confidence_score"],
                    estimate["rent_confidence_grade"],
                    estimate["deal_ranking_rent_source"],
                    estimate["evidence_window_months"],
                    estimate["latest_lease_date"],
                    estimate["evidence_count"],
                    estimate["direct_evidence_count"],
                    estimate["older_evidence_count"],
                    estimate["outliers_removed_count"],
                    estimate["rent_spread_pct"],
                    a["bedroom_inference_status"],
                    estimate["manual_check_required"],
                    estimate["manual_check_reason"],
                    estimate["warning_flags"],
                    estimate["method"],
                    estimate["method_notes"],
                    args.rental_db,
                    args.sales_db,
                    now,
                ),
            )
            estimate_id = cursor.lastrowid
            estimate_count += 1
            if estimate["manual_check_required"]:
                manual_count += 1
            score = estimate["rent_confidence_score"]
            if score >= 80:
                high_count += 1
            elif score >= 60:
                medium_count += 1
            else:
                low_count += 1

            removed_counter = Counter(estimate["removed_rents"])
            for comp in estimate["selected_comps"]:
                excluded = 0
                reason = None
                rent = comp["rent"]
                if removed_counter[rent] > 0:
                    excluded = 1
                    reason = "outlier_removed"
                    removed_counter[rent] -= 1
                conn.execute(
                    """
                    INSERT INTO rent_estimate_evidence
                    (rent_estimate_id, project, bedrooms, rental_band_label, leaseDate,
                     rent, areaSqm, included_in_conservative, included_in_base,
                     included_in_optimistic, excluded, exclusion_reason, merge_source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        estimate_id,
                        comp["project"],
                        comp["bedrooms"],
                        comp["band_label"],
                        comp["leaseDate"],
                        comp["rent"],
                        comp["areaSqm"],
                        0 if excluded else 1,
                        0 if excluded else 1,
                        0 if excluded else 1,
                        excluded,
                        reason,
                        comp["merge_source"],
                    ),
                )

        if estimate_count % 1000 == 0:
            conn.commit()
            print(f"Created {estimate_count:,} rent estimate rows...")

    finished = datetime.now().isoformat()
    conn.execute(
        """
        INSERT INTO rent_estimate_run_log
        (run_started_at, run_finished_at, source_rental_db, source_sales_db,
         rental_bands_created, unit_archetypes_created, rent_estimates_created,
         manual_check_count, high_confidence_count, medium_confidence_count,
         low_confidence_count, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            started,
            finished,
            args.rental_db,
            args.sales_db,
            rental_band_count,
            len(archetypes),
            estimate_count,
            manual_count,
            high_count,
            medium_count,
            low_count,
            "V2 builder: same-project bedroom/band estimates with cluster-aware rent pools, tighter outlier handling, and size/layout families.",
        ),
    )

    conn.executescript(
        """
        CREATE INDEX idx_archetypes_project_size ON project_unit_archetypes(normalized_project, exact_area_sqm);
        CREATE INDEX idx_archetypes_band ON project_unit_archetypes(normalized_project, rental_band_label);
        CREATE INDEX idx_estimates_project_size ON project_unit_rent_estimates(normalized_project, exact_area_sqm);
        CREATE INDEX idx_estimates_grade ON project_unit_rent_estimates(rent_confidence_grade);
        CREATE INDEX idx_estimates_manual ON project_unit_rent_estimates(manual_check_required);
        CREATE INDEX idx_evidence_estimate ON rent_estimate_evidence(rent_estimate_id);
        """
    )
    conn.commit()
    conn.close()

    print(f"Done. Output DB: {output_path}")
    print(f"Rental bands: {rental_band_count:,}")
    print(f"Unit archetypes: {len(archetypes):,}")
    print(f"Rent estimates: {estimate_count:,}")
    print(f"Manual checks: {manual_count:,}")


if __name__ == "__main__":
    main()
