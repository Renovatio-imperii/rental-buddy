"""Build map-ready Singapore fitness and wellness location artifacts."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def norm(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", (value or "").upper()).strip()


def distance_m(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    dy = (a_lat - b_lat) * 111_320
    dx = (a_lon - b_lon) * 111_320 * math.cos(math.radians((a_lat + b_lat) / 2))
    return math.hypot(dx, dy)


def load_addresses(path: Path, cell: float = 0.002):
    grid = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                lat, lon = float(row["LATITUDE"]), float(row["LONGITUDE"])
            except (TypeError, ValueError):
                continue
            postal = str(row.get("POSTAL") or "").strip()
            if not re.fullmatch(r"\d{6}", postal) or postal == "000000":
                postal = ""
            row.update(latitude=lat, longitude=lon, postal=postal)
            grid[(int(lat / cell), int(lon / cell))].append(row)
    return grid


def nearest_address(grid, lat: float, lon: float, cell: float = 0.002, limit_m: float = 100):
    key = (int(lat / cell), int(lon / cell))
    best, best_distance = None, float("inf")
    for y in range(key[0] - 1, key[0] + 2):
        for x in range(key[1] - 1, key[1] + 2):
            for candidate in grid.get((y, x), []):
                current = distance_m(lat, lon, candidate["latitude"], candidate["longitude"])
                if current < best_distance:
                    best, best_distance = candidate, current
    return (best, best_distance) if best and best_distance <= limit_m else (None, None)


def osm_category(tags: dict[str, str]) -> str | None:
    leisure, amenity = tags.get("leisure", ""), tags.get("amenity", "")
    sport = norm(tags.get("sport", ""))
    name = norm(" ".join((tags.get("name", ""), tags.get("brand", ""))))
    if leisure == "fitness_station":
        return "outdoor_fitness_station"
    if leisure in {"track", "pitch", "playground"} and leisure != "fitness_centre":
        return None
    if re.search(r"PILATES|REFORMER", name) or "PILATES" in sport:
        return "pilates_studio"
    if re.search(r"YOGA", name) or "YOGA" in sport:
        return "yoga_studio"
    if re.search(r"BARRE", name):
        return "barre_studio"
    if re.search(r"SPIN|SPINNING|RIDE|CYCLE", name) or sport == "CYCLING":
        return "spin_cycling_studio"
    if re.search(r"BOXING|MUAY THAI|KICKBOX", name) or any(word in sport for word in ("BOXING", "MUAY THAI", "KICKBOX")):
        return "boxing_kickboxing_studio"
    if amenity == "dojo" or re.search(r"MARTIAL|TAEKWONDO|KARATE|JIU JITSU|BJJ|JUDO", name) or any(word in sport for word in ("MARTIAL", "TAEKWONDO", "KARATE", "JUDO")):
        return "martial_arts_studio"
    if re.search(r"CROSSFIT|FUNCTIONAL|\bF45\b|\bBFT\b|HYROX", name) or "CROSSFIT" in sport:
        return "functional_training"
    if leisure == "dance" or "DANCE" in sport:
        return "dance_fitness_candidate"
    if leisure == "fitness_centre" or any(word in sport for word in ("FITNESS", "WEIGHTLIFT", "BODYBUILD", "AEROBIC", "GYM")):
        return "gym_fitness_centre"
    return None


def osm_address(tags: dict[str, str]):
    postal = re.sub(r"\D", "", tags.get("addr:postcode", ""))
    if not re.fullmatch(r"\d{6}", postal) or postal == "000000":
        postal = ""
    full = tags.get("addr:full", "").strip()
    if not full:
        full = " ".join(part for part in (tags.get("addr:housenumber", "").strip(), tags.get("addr:street", "").strip()) if part)
    return full, postal


def commercial_category(name: str) -> str | None:
    """Classify address-index results conservatively; avoid unrelated buildings."""
    value = norm(name)
    if re.search(r"PILATES|REFORMER", value):
        return "pilates_studio"
    if re.search(r"YOGA", value):
        return "yoga_studio"
    if re.search(r"BARRE", value):
        return "barre_studio"
    if re.search(r"SPIN|SPINNING|INDOOR CYCL|RIDE STUDIO", value):
        return "spin_cycling_studio"
    if re.search(r"BOXING|MUAY THAI|KICKBOX", value):
        return "boxing_kickboxing_studio"
    if re.search(r"MARTIAL ARTS|TAEKWONDO|KARATE|JIU JITSU|BJJ|JUDO|AIKIDO|WUSHU", value):
        return "martial_arts_studio"
    if re.search(r"CROSSFIT|FUNCTIONAL TRAIN|\bF45\b|\bBFT\b|HYROX", value):
        return "functional_training"
    if re.search(r"DANCE (FITNESS|STUDIO)|ZUMBA", value):
        return "dance_fitness_candidate"
    if re.search(r"\bGYM\b|FITNESS (CENTRE|CENTER|CLUB|STUDIO|FIRST)|ANYTIME FITNESS|VIRGIN ACTIVE|PURE FITNESS", value):
        return "gym_fitness_centre"
    return None


def valid_postal(value: object) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits if re.fullmatch(r"\d{6}", digits) and digits != "000000" else ""


def load_commercial_onemap(path: Path | None, checked_at: str, grid) -> list[dict]:
    if not path or not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = []
    for item in payload.get("candidates", []):
        name = str(item.get("SEARCHVAL") or "").strip()
        category = commercial_category(name)
        if not category:
            continue
        try:
            lat, lon = float(item["LATITUDE"]), float(item["LONGITUDE"])
        except (KeyError, TypeError, ValueError):
            continue
        address = str(item.get("ADDRESS") or "").strip()
        postal = valid_postal(item.get("POSTAL"))
        nearest_distance = None
        if not postal or not address:
            nearest, nearest_distance = nearest_address(grid, lat, lon)
            if nearest:
                address = address or str(nearest.get("ADDRESS") or "").strip()
                postal = postal or nearest.get("postal", "")
        if re.search(r"TAXI STAND|PUMP SUMP", norm(name)):
            continue
        records.append({
            "location_id": "onemap:search:" + re.sub(r"[^a-z0-9]+", "-", f"{norm(name).lower()}-{postal}-{lat:.6f}-{lon:.6f}").strip("-"),
            "name": name, "brand": "", "category": category,
            "full_address": address, "unit_number": "", "postal_code": postal,
            "latitude": lat, "longitude": lon, "opening_hours": "", "website": "", "phone": "",
            "source": "OneMap Search address index", "source_url": "https://www.onemap.gov.sg/",
            "source_updated_at": "", "address_source": "OneMap Search address index",
            "nearest_address_distance_m": round(nearest_distance, 1) if nearest_distance is not None else "", "confidence": "medium",
            "verification_tier": "government_address_index_candidate",
            "operational_status": "address_indexed_needs_live_check", "verified_at": checked_at,
            "license": "Singapore government OneMap attribution",
        })
    return records


def load_commercial_supplement(path: Path | None, checked_at: str, grid,
                               geocodes_path: Path | None = None) -> list[dict]:
    if not path or not path.exists():
        return []
    postal_index = {}
    for candidates in grid.values():
        for candidate in candidates:
            if candidate.get("postal"):
                postal_index.setdefault(candidate["postal"], candidate)
    live_geocodes = {}
    if geocodes_path and geocodes_path.exists():
        live_geocodes = json.loads(geocodes_path.read_text(encoding="utf-8")).get("geocodes", {})
    records = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for item in csv.DictReader(handle):
            postal = valid_postal(item.get("postal_code"))
            address_match = postal_index.get(postal)
            live_match = live_geocodes.get(postal)
            if not address_match and not live_match:
                continue
            latitude = address_match["latitude"] if address_match else float(live_match["LATITUDE"])
            longitude = address_match["longitude"] if address_match else float(live_match["LONGITUDE"])
            coordinate_source = "OneMap-derived address snapshot (2020)" if address_match else "OneMap Search exact postal match (current fetch)"
            name = item["name"].strip()
            records.append({
                "location_id": f"directory:{re.sub(r'[^a-z0-9]+', '-', norm(name).lower()).strip('-')}:{postal}",
                "name": name, "brand": name.split()[0] if name else "", "category": item["category"],
                "full_address": item["full_address"].strip(), "unit_number": "", "postal_code": postal,
                "latitude": latitude, "longitude": longitude,
                "opening_hours": "", "website": item.get("website", ""), "phone": "",
                "source": "Official operator pages + fit.sg directory cross-check",
                "source_url": item.get("source_url", ""), "source_updated_at": "",
                "address_source": f"Published operator/directory address; {coordinate_source}",
                "nearest_address_distance_m": "", "confidence": "medium",
                "verification_tier": "commercial_directory_cross_check",
                "operational_status": "published_location_needs_live_check", "verified_at": checked_at,
                "license": "Reference metadata only; source URLs retained",
            })
    return records


def build(osm_path: Path, sportsg_path: Path, address_path: Path, csv_path: Path, db_path: Path,
          commercial_path: Path | None = None, unresolved_path: Path | None = None,
          supplement_path: Path | None = None, supplement_geocodes_path: Path | None = None):
    grid = load_addresses(address_path)
    checked_at = datetime.now(timezone.utc).isoformat()
    raw = json.loads(osm_path.read_text(encoding="utf-8"))
    records = []
    for element in raw.get("elements", []):
        tags = element.get("tags") or {}
        category = osm_category(tags)
        if not category:
            continue
        lat = element.get("lat", (element.get("center") or {}).get("lat"))
        lon = element.get("lon", (element.get("center") or {}).get("lon"))
        if lat is None or lon is None:
            continue
        lat, lon = float(lat), float(lon)
        fallback_name = "Unnamed outdoor fitness station" if category == "outdoor_fitness_station" else "Unnamed fitness location"
        name = (tags.get("name:en") or tags.get("name") or tags.get("brand") or fallback_name).strip()
        address, postal = osm_address(tags)
        address_source, nearest_distance = "OpenStreetMap", None
        if not address or not postal:
            nearest, nearest_distance = nearest_address(grid, lat, lon)
            if nearest:
                address = address or str(nearest.get("ADDRESS") or "").strip()
                postal = postal or nearest.get("postal", "")
                address_source = "OpenStreetMap + OneMap-derived nearest address (2020-06-10)"
        named = not name.startswith("Unnamed ")
        confidence = "high" if named and address and postal and category != "dance_fitness_candidate" else "medium" if named else "low"
        records.append({
            "location_id": f"osm:{element['type']}:{element['id']}", "name": name,
            "brand": tags.get("brand", ""), "category": category,
            "full_address": address, "unit_number": tags.get("addr:unit", ""),
            "postal_code": postal, "latitude": lat, "longitude": lon,
            "opening_hours": tags.get("opening_hours", ""),
            "website": tags.get("website") or tags.get("contact:website", ""),
            "phone": tags.get("phone") or tags.get("contact:phone", ""),
            "source": "OpenStreetMap", "source_url": f"https://www.openstreetmap.org/{element['type']}/{element['id']}",
            "source_updated_at": element.get("timestamp", ""), "address_source": address_source,
            "nearest_address_distance_m": round(nearest_distance, 1) if nearest_distance is not None else "",
            "confidence": confidence, "verification_tier": "community_map",
            "operational_status": "mapped_needs_live_check", "verified_at": checked_at,
            "license": "OpenStreetMap ODbL 1.0; OneMap-derived address attribution where used",
        })

    sportsg = json.loads(sportsg_path.read_text(encoding="utf-8"))
    metadata = (sportsg.get("SrchResults") or [{}])[0]
    for item in (sportsg.get("SrchResults") or [])[1:]:
        name = str(item.get("NAME") or "").strip()
        if "SPORT CENTRE" not in norm(name):
            continue
        try:
            lat, lon = (float(value.strip()) for value in item["LatLng"].split(","))
        except (KeyError, TypeError, ValueError):
            continue
        postal = valid_postal(item.get("ADDRESSPOSTALCODE"))
        address = " ".join(str(item.get(key) or "").strip() for key in ("ADDRESSBLOCKHOUSENUMBER", "ADDRESSSTREETNAME") if str(item.get(key) or "").strip())
        records.append({
            "location_id": f"onemap:sportsg:{norm(name).lower().replace(' ', '-')}", "name": name,
            "brand": "ActiveSG / SportSG", "category": "public_sport_centre_candidate",
            "full_address": address, "unit_number": "", "postal_code": postal,
            "latitude": lat, "longitude": lon, "opening_hours": "",
            "website": item.get("DESCRIPTION", ""), "phone": "",
            "source": "Sport Singapore via OneMap", "source_url": item.get("DESCRIPTION", ""),
            "source_updated_at": metadata.get("DateTime", ""), "address_source": "Sport Singapore via OneMap",
            "nearest_address_distance_m": "", "confidence": "medium",
            "verification_tier": "government_facility_candidate",
            "operational_status": "sport_centre_needs_gym_facility_check", "verified_at": checked_at,
            "license": "Singapore government open data / OneMap attribution",
        })

    records.extend(load_commercial_onemap(commercial_path, checked_at, grid))
    records.extend(load_commercial_supplement(supplement_path, checked_at, grid, supplement_geocodes_path))

    # Remove duplicate representations of the same named facility within 20m.
    deduped = []
    priority = {"government_facility_candidate": 0, "community_map": 1, "government_address_index_candidate": 2}
    for record in sorted(records, key=lambda row: (row["name"].startswith("Unnamed "), priority.get(row["verification_tier"], 9))):
        duplicate = next((saved for saved in deduped if norm(saved["name"]) == norm(record["name"]) and distance_m(saved["latitude"], saved["longitude"], record["latitude"], record["longitude"]) <= 40), None)
        if not duplicate:
            deduped.append(record)
    unresolved = []
    complete = []
    for record in deduped:
        reasons = []
        if not record["full_address"]:
            reasons.append("missing_full_address")
        if not re.fullmatch(r"\d{6}", str(record["postal_code"])) or record["postal_code"] == "000000":
            reasons.append("missing_or_invalid_postal_code")
        if reasons:
            unresolved.append({**record, "exclusion_reason": ";".join(reasons)})
        else:
            complete.append(record)
    complete.sort(key=lambda row: (row["category"], norm(row["name"]), row["location_id"]))
    unresolved.sort(key=lambda row: (row["category"], norm(row["name"]), row["location_id"]))

    fields = list(complete[0])
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader(); writer.writerows(complete)
    if unresolved_path:
        unresolved_path.parent.mkdir(parents=True, exist_ok=True)
        unresolved_fields = fields + ["exclusion_reason"]
        with unresolved_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=unresolved_fields)
            writer.writeheader(); writer.writerows(unresolved)
    if db_path.exists():
        db_path.unlink()
    db = sqlite3.connect(db_path)
    columns = ",".join(f'"{field}" REAL' if field in {"latitude", "longitude", "nearest_address_distance_m"} else f'"{field}" TEXT' for field in fields)
    db.execute(f"CREATE TABLE fitness_locations ({columns}, PRIMARY KEY(location_id))")
    placeholders = ",".join("?" for _ in fields)
    db.executemany(f"INSERT INTO fitness_locations ({','.join(fields)}) VALUES ({placeholders})", ([row[field] for field in fields] for row in complete))
    db.execute("CREATE INDEX fitness_coordinates ON fitness_locations(latitude,longitude)")
    db.execute("CREATE INDEX fitness_category ON fitness_locations(category)")
    db.execute("CREATE INDEX fitness_postal ON fitness_locations(postal_code)")
    db.commit(); db.close()
    return {
        "locations": len(complete),
        "indoor_or_studio": sum(row["category"] != "outdoor_fitness_station" for row in complete),
        "outdoor_fitness_stations": sum(row["category"] == "outdoor_fitness_station" for row in complete),
        "named": sum(not row["name"].startswith("Unnamed ") for row in complete),
        "with_address": len(complete), "with_postal": len(complete),
        "excluded_unresolved": len(unresolved),
        "commercial_address_candidates": sum(row["verification_tier"] == "government_address_index_candidate" for row in complete),
        "commercial_directory_rows": sum(row["verification_tier"] == "commercial_directory_cross_check" for row in complete),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--osm", type=Path, required=True); parser.add_argument("--sportsg", type=Path, required=True)
    parser.add_argument("--addresses", type=Path, required=True); parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--commercial-onemap", type=Path); parser.add_argument("--unresolved", type=Path)
    parser.add_argument("--commercial-supplement", type=Path)
    parser.add_argument("--commercial-supplement-geocodes", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.osm, args.sportsg, args.addresses, args.csv, args.db,
                           args.commercial_onemap, args.unresolved, args.commercial_supplement,
                           args.commercial_supplement_geocodes), indent=2))


if __name__ == "__main__":
    main()
