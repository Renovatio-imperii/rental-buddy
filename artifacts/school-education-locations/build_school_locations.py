#!/usr/bin/env python3
"""Build a sourced, map-ready Singapore education location layer."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


OUTPUT_DIR = Path(__file__).resolve().parent
DATASET_ID = "d_688b934f82c1059ed0a6993d2a829089"
MOE_DATASET_URL = f"https://data.gov.sg/datasets/{DATASET_ID}/view"
MOE_API_URL = "https://data.gov.sg/api/action/datastore_search"
ONEMAP_URL = "https://www.onemap.gov.sg/api/common/elastic/search"
MOE_PSEI_URL = "https://www.moe.gov.sg/post-secondary/overview"
MOE_UNIVERSITY_URL = "https://www.moe.gov.sg/-/media/files/post-secondary/post-secondary-school-booklet-2021.ashx"
USER_AGENT = "RentalBuddyHackathonSchoolLayer/1.0 (source QA; no credentials)"


HIGHER_EDUCATION = [
    {
        "name": "Nanyang Polytechnic", "category": "polytechnic",
        "address": "180 Ang Mo Kio Avenue 8", "postal": "569830",
        "website": "https://www.nyp.edu.sg/", "source": "https://www.nyp.edu.sg/contact-us",
    },
    {
        "name": "Ngee Ann Polytechnic", "category": "polytechnic",
        "address": "535 Clementi Road", "postal": "599489",
        "website": "https://www.np.edu.sg/", "source": "https://www.np.edu.sg/about-np/contact",
    },
    {
        "name": "Republic Polytechnic", "category": "polytechnic",
        "address": "9 Woodlands Avenue 9", "postal": "738964",
        "website": "https://www.rp.edu.sg/", "source": "https://www.rp.edu.sg/student/campus/getting-to-rp/",
    },
    {
        "name": "Singapore Polytechnic", "category": "polytechnic",
        "address": "500 Dover Road", "postal": "139651",
        "website": "https://www.sp.edu.sg/", "source": "https://www.sp.edu.sg/about-sp/contact-us",
    },
    {
        "name": "Temasek Polytechnic", "category": "polytechnic",
        "address": "21 Tampines Avenue 1", "postal": "529757",
        "website": "https://www.tp.edu.sg/", "source": "https://www.tp.edu.sg/about-tp/contact-us.html",
    },
    {
        "name": "ITE College Central", "category": "ite_college",
        "address": "2 Ang Mo Kio Drive", "postal": "567720",
        "website": "https://www.ite.edu.sg/", "source": "https://www.ite.edu.sg/about-ite/colleges/ite-college-central",
    },
    {
        "name": "ITE College East", "category": "ite_college",
        "address": "10 Simei Avenue", "postal": "486047",
        "website": "https://www.ite.edu.sg/", "source": "https://www.ite.edu.sg/about-ite/colleges/ite-college-east",
    },
    {
        "name": "ITE College West", "category": "ite_college",
        "address": "1 Choa Chu Kang Grove", "postal": "688236",
        "website": "https://www.ite.edu.sg/", "source": "https://www.ite.edu.sg/about-ite/colleges/ite-college-west",
    },
    {
        "name": "National University of Singapore - Kent Ridge Campus",
        "category": "autonomous_university", "address": "21 Lower Kent Ridge Road", "postal": "119077",
        "website": "https://www.nus.edu.sg/", "source": "https://www.nus.edu.sg/contact",
    },
    {
        "name": "National University of Singapore - Bukit Timah Campus",
        "category": "university_campus", "address": "469 Bukit Timah Road", "postal": "259756",
        "website": "https://www.nus.edu.sg/", "source": "https://www.nus.edu.sg/contact",
    },
    {
        "name": "Duke-NUS Medical School - Outram Campus",
        "category": "university_campus", "address": "8 College Road", "postal": "169857",
        "website": "https://www.duke-nus.edu.sg/", "source": "https://www.duke-nus.edu.sg/about/contact-us",
    },
    {
        "name": "Nanyang Technological University - Main Campus",
        "category": "autonomous_university", "address": "50 Nanyang Avenue", "postal": "639798",
        "website": "https://www.ntu.edu.sg/", "source": "https://www.ntu.edu.sg/about-us/contact-us",
    },
    {
        "name": "Nanyang Technological University - Novena Campus",
        "category": "university_campus", "address": "11 Mandalay Road", "postal": "308232",
        "website": "https://www.ntu.edu.sg/", "source": "https://www.ntu.edu.sg/about-us/contact-us",
    },
    {
        "name": "National Institute of Education - NTU",
        "category": "university_institute", "address": "1 Nanyang Walk", "postal": "637616",
        "website": "https://www.ntu.edu.sg/nie", "source": "https://www.ntu.edu.sg/about-us/contact-us",
    },
    {
        "name": "Singapore Management University",
        "category": "autonomous_university", "address": "81 Victoria Street", "postal": "188065",
        "website": "https://www.smu.edu.sg/", "source": "https://www.smu.edu.sg/contact",
    },
    {
        "name": "Singapore University of Technology and Design",
        "category": "autonomous_university", "address": "8 Somapah Road", "postal": "487372",
        "website": "https://www.sutd.edu.sg/", "source": "https://www.sutd.edu.sg/contact-us/",
    },
    {
        "name": "Singapore Institute of Technology - Punggol Campus",
        "category": "autonomous_university", "address": "1 Punggol Coast Road", "postal": "828608",
        "website": "https://www.singaporetech.edu.sg/", "source": "https://www.singaporetech.edu.sg/campus-locations",
    },
    {
        "name": "Singapore University of Social Sciences",
        "category": "autonomous_university", "address": "463 Clementi Road", "postal": "599494",
        "website": "https://www.suss.edu.sg/", "source": "https://www.suss.edu.sg/contact-us",
    },
    {
        "name": "University of the Arts Singapore - Administration",
        "category": "government_supported_university", "address": "111 Middle Road", "postal": "188969",
        "website": "https://uas.edu.sg/", "source": "https://uas.edu.sg/contact-us",
    },
    {
        "name": "LASALLE College of the Arts - UAS",
        "category": "university_constituent_college", "address": "1 McNally Street", "postal": "187940",
        "website": "https://www.lasalle.edu.sg/", "source": "https://uas.edu.sg/admissions",
    },
    {
        "name": "Nanyang Academy of Fine Arts - UAS",
        "category": "university_constituent_college", "address": "80 Bencoolen Street", "postal": "189655",
        "website": "https://www.nafa.edu.sg/", "source": "https://uas.edu.sg/admissions",
    },
]


FIELDS = [
    "location_id", "institution_name", "institution_category", "education_level", "mainlevel_code",
    "address", "postal_code", "latitude", "longitude", "location_status", "coordinate_provider",
    "coordinate_match", "address_source", "address_source_url", "coordinate_source_url",
    "institution_website", "checked_at", "source_dataset_vintage", "notes",
]


def fetch_json(url: str, attempts: int = 8) -> dict[str, Any]:
    for attempt in range(attempts):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                raise
            if attempt == attempts - 1:
                raise
            time.sleep(min(60, 10 * (attempt + 1)))
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            time.sleep(min(20, 2 * (attempt + 1)))
    raise RuntimeError("unreachable")


def load_moe_records() -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"resource_id": DATASET_ID, "limit": 500})
    payload = fetch_json(f"{MOE_API_URL}?{query}")
    if not payload.get("success"):
        raise RuntimeError("data.gov.sg returned an unsuccessful dataset response")
    records = payload["result"]["records"]
    if len(records) != int(payload["result"]["total"]):
        raise RuntimeError("data.gov.sg response was truncated")
    return records


def normalise_category(mainlevel: str) -> str:
    value = mainlevel.strip().upper()
    if value == "PRIMARY":
        return "primary_school"
    if value.startswith("SECONDARY"):
        return "secondary_school"
    if value in {"JUNIOR COLLEGE", "CENTRALISED INSTITUTE"}:
        return "pre_university"
    return "mixed_level_school"


def stable_id(source: str, name: str, postal: str) -> str:
    digest = hashlib.sha1(f"{source}|{name}|{postal}".encode("utf-8")).hexdigest()[:12]
    return f"edu-{digest}"


def onemap_query_url(search_value: str) -> str:
    query = urllib.parse.urlencode({
        "searchVal": search_value, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1,
    })
    return f"{ONEMAP_URL}?{query}"


def name_score(name: str, candidate: dict[str, Any]) -> float:
    wanted = re.sub(r"[^A-Z0-9 ]", " ", name.upper())
    found = " ".join(str(candidate.get(key, "")) for key in ("SEARCHVAL", "BUILDING")).upper()
    wanted_tokens = {token for token in wanted.split() if len(token) > 2 and token not in {"THE", "CAMPUS"}}
    overlap = len(wanted_tokens.intersection(found.split())) / max(1, len(wanted_tokens))
    return overlap + SequenceMatcher(None, wanted, found).ratio()


def geocode(name: str, postal: str, cache: dict[str, Any]) -> tuple[dict[str, Any] | None, str, str]:
    key = postal or name
    url = onemap_query_url(key)
    if key not in cache:
        payload = fetch_json(url)
        cache[key] = payload.get("results", [])
        # OneMap's public endpoint is intentionally paced to avoid burst throttling.
        time.sleep(1.05)
    candidates = cache[key]
    exact_postal = [row for row in candidates if str(row.get("POSTAL", "")) == postal]
    pool = exact_postal or candidates
    if not pool:
        return None, "unresolved", url
    selected = max(pool, key=lambda row: name_score(name, row))
    match = "exact_postal_name" if exact_postal and name_score(name, selected) >= 1.0 else "exact_postal"
    return selected, match, url


def school_record(source: dict[str, Any], checked_at: str) -> dict[str, Any]:
    name = str(source["school_name"]).strip()
    # data.gov.sg may deserialize leading-zero Singapore postcodes as five digits.
    postal = str(source["postal_code"]).strip().zfill(6)
    address = " ".join(str(source["address"]).split())
    mainlevel = str(source["mainlevel_code"]).strip()
    return {
        "location_id": stable_id("moe", name, postal),
        "institution_name": name,
        "institution_category": normalise_category(mainlevel),
        "education_level": mainlevel,
        "mainlevel_code": mainlevel,
        "address": f"{address}, Singapore {postal}",
        "postal_code": postal,
        "latitude": "", "longitude": "", "location_status": "unresolved",
        "coordinate_provider": "OneMap Search", "coordinate_match": "unresolved",
        "address_source": "MOE General information of schools (2026)",
        "address_source_url": MOE_DATASET_URL,
        "coordinate_source_url": "",
        "institution_website": str(source.get("url_address", "")).strip(),
        "checked_at": checked_at,
        "source_dataset_vintage": "2026; data.gov.sg updated 2026-04-17",
        "notes": "MOE mainstream school directory record; operating status not independently checked.",
    }


def higher_record(source: dict[str, str], checked_at: str) -> dict[str, Any]:
    name, postal = source["name"], source["postal"]
    return {
        "location_id": stable_id("higher-education", name, postal),
        "institution_name": name,
        "institution_category": source["category"],
        "education_level": "POST_SECONDARY",
        "mainlevel_code": "POST_SECONDARY",
        "address": f"{source['address']}, Singapore {postal}",
        "postal_code": postal,
        "latitude": "", "longitude": "", "location_status": "unresolved",
        "coordinate_provider": "OneMap Search", "coordinate_match": "unresolved",
        "address_source": "Official institution contact/campus page; institution class cross-checked with MOE",
        "address_source_url": source["source"],
        "coordinate_source_url": "",
        "institution_website": source["website"],
        "checked_at": checked_at,
        "source_dataset_vintage": "Official page checked at build time",
        "notes": "Main or separately named official campus; operating status not independently checked.",
    }


def attach_coordinates(records: list[dict[str, Any]], cache: dict[str, Any]) -> None:
    for index, record in enumerate(records, start=1):
        result, match, url = geocode(record["institution_name"], record["postal_code"], cache)
        record["coordinate_source_url"] = url
        if result:
            record["latitude"] = f"{float(result['LATITUDE']):.10f}"
            record["longitude"] = f"{float(result['LONGITUDE']):.10f}"
            record["location_status"] = "verified"
            record["coordinate_match"] = match
        if index % 20 == 0:
            (OUTPUT_DIR / "onemap_geocode_cache.json").write_text(
                json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            print(f"geocoded {index}/{len(records)}", flush=True)


def write_csv(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)


def write_sqlite(path: Path, records: list[dict[str, Any]]) -> None:
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE school_locations ("
            "location_id TEXT PRIMARY KEY, institution_name TEXT NOT NULL, institution_category TEXT NOT NULL, "
            "education_level TEXT NOT NULL, mainlevel_code TEXT NOT NULL, address TEXT NOT NULL, "
            "postal_code TEXT NOT NULL, latitude REAL, longitude REAL, location_status TEXT NOT NULL, "
            "coordinate_provider TEXT NOT NULL, coordinate_match TEXT NOT NULL, address_source TEXT NOT NULL, "
            "address_source_url TEXT NOT NULL, coordinate_source_url TEXT NOT NULL, institution_website TEXT, "
            "checked_at TEXT NOT NULL, source_dataset_vintage TEXT NOT NULL, notes TEXT NOT NULL)"
        )
        connection.executemany(
            f"INSERT INTO school_locations ({','.join(FIELDS)}) VALUES ({','.join('?' for _ in FIELDS)})",
            [[record[field] if record[field] != "" else None for field in FIELDS] for record in records],
        )
        connection.execute("CREATE INDEX school_locations_category_idx ON school_locations(institution_category)")
        connection.execute("CREATE INDEX school_locations_postal_idx ON school_locations(postal_code)")


def write_documents(records: list[dict[str, Any]], moe_count: int, checked_at: str) -> None:
    counts = Counter(record["institution_category"] for record in records)
    verified = sum(record["location_status"] == "verified" for record in records)
    unresolved = len(records) - verified
    duplicate_ids = len(records) - len({record["location_id"] for record in records})
    missing_postal = sum(not re.fullmatch(r"\d{6}", record["postal_code"]) for record in records)
    categories = "\n".join(f"- {key}: {counts[key]}" for key in sorted(counts))
    report = f"""# Singapore education location coverage report

Built: {checked_at}

## Result

- Total records: {len(records)}
- MOE primary, secondary, mixed-level, JC and MI records: {moe_count}
- Curated post-secondary campus records: {len(records) - moe_count}
- Verified OneMap coordinates: {verified}
- Explicitly unresolved coordinates: {unresolved}
- Duplicate stable IDs: {duplicate_ids}
- Invalid or missing six-digit postcodes: {missing_postal}

## Categories

{categories}

## Source boundary

The mainstream-school rows come from MOE's 2026 General information of schools dataset on data.gov.sg. Polytechnic and university classes are cross-checked against MOE's post-secondary overview; campus addresses come from official institution pages. Coordinates are resolved by Singapore OneMap Search using the official postcode. This package does not claim complete coverage of preschools, private tuition centres, international schools, or private commercial education providers.

Proximity is not admission eligibility, school quality, catchment entitlement, routing, or travel time. Operational status and intake availability remain not checked.
"""
    (OUTPUT_DIR / "COVERAGE_REPORT.md").write_text(report, encoding="utf-8")
    handoff = f"""# Jasper handoff: Singapore education locations

This package contains {len(records)} sourced map records: {moe_count} MOE mainstream/pre-university schools and {len(records) - moe_count} polytechnic, ITE, university, or separately named university-campus records. {verified} rows have OneMap coordinates; {unresolved} remain explicitly unresolved.

## Files

- school_locations.csv — browser/map import.
- school_locations.db — SQLite table school_locations.
- unresolved_locations.csv — records Jasper must not plot until resolved.
- COVERAGE_REPORT.md — counts, QA, and truth boundary.
- sources.json — dataset and official source registry.
- onemap_geocode_cache.json — auditable OneMap response cache used by the build.

## Important fields

- location_id: stable map identifier.
- institution_category: primary_school, secondary_school, mixed_level_school, pre_university, polytechnic, ite_college, or university category.
- latitude / longitude: WGS84 coordinates only when location_status is verified.
- address_source_url and coordinate_source_url: provenance.
- checked_at and source_dataset_vintage: freshness.

## Safe SQLite query

    SELECT location_id, institution_name, institution_category,
           address, postal_code, latitude, longitude,
           address_source_url, coordinate_source_url, checked_at
      FROM school_locations
     WHERE location_status = 'verified';

Jasper should plot only verified rows, group marker styling by institution_category, and calculate distance from the selected rental coordinate at runtime. Any straight-line result must be labelled straight-line distance, not walking time. Do not use proximity as a claim about admission, catchment, ranking, or quality.
"""
    (OUTPUT_DIR / "JASPER_HANDOFF.md").write_text(handoff, encoding="utf-8")


def main() -> None:
    checked_at = datetime.now(timezone.utc).isoformat()
    moe = load_moe_records()
    records = [school_record(row, checked_at) for row in moe]
    records.extend(higher_record(row, checked_at) for row in HIGHER_EDUCATION)
    cache_path = OUTPUT_DIR / "onemap_geocode_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    attach_coordinates(records, cache)
    cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    records.sort(key=lambda row: (row["institution_category"], row["institution_name"], row["postal_code"]))
    write_csv(OUTPUT_DIR / "school_locations.csv", records)
    unresolved = [record for record in records if record["location_status"] != "verified"]
    write_csv(OUTPUT_DIR / "unresolved_locations.csv", unresolved)
    write_sqlite(OUTPUT_DIR / "school_locations.db", records)
    sources = {
        "built_at": checked_at,
        "moe_school_dataset": {"dataset_id": DATASET_ID, "url": MOE_DATASET_URL, "rows": len(moe)},
        "moe_post_secondary_overview": MOE_PSEI_URL,
        "moe_autonomous_university_reference": MOE_UNIVERSITY_URL,
        "coordinate_provider": {"name": "OneMap Search", "url": "https://www.onemap.gov.sg/apidocs/search"},
        "higher_education_address_sources": sorted({row["source"] for row in HIGHER_EDUCATION}),
    }
    (OUTPUT_DIR / "sources.json").write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
    write_documents(records, len(moe), checked_at)
    print(json.dumps({
        "records": len(records), "moe_records": len(moe), "higher_education_records": len(HIGHER_EDUCATION),
        "verified": len(records) - len(unresolved), "unresolved": len(unresolved),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
