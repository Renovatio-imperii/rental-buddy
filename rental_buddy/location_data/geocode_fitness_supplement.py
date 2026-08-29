"""Resolve commercial supplement postcodes with OneMap Search without storing credentials."""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

SEARCH_URL = "https://www.onemap.gov.sg/api/common/elastic/search"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get("ONEMAP_TOKEN")
    if not token:
        raise SystemExit("ONEMAP_TOKEN is required")
    rows = list(csv.DictReader(args.input.open(encoding="utf-8-sig", newline="")))
    geocodes, errors = {}, []
    for postal in sorted({row["postal_code"] for row in rows}):
        params = urllib.parse.urlencode({"searchVal": postal, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1})
        request = urllib.request.Request(f"{SEARCH_URL}?{params}", headers={"Authorization": token})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            matches = [result for result in payload.get("results", []) if str(result.get("POSTAL")) == postal]
            if matches:
                geocodes[postal] = matches[0]
            else:
                errors.append({"postal_code": postal, "error": "no exact postal match"})
        except Exception as exc:
            errors.append({"postal_code": postal, "error": str(exc)})
        time.sleep(0.12)
    args.output.write_text(json.dumps({"geocodes": geocodes, "errors": errors}, indent=2), encoding="utf-8")
    print(json.dumps({"requested": len({row['postal_code'] for row in rows}), "resolved": len(geocodes), "errors": len(errors)}))


if __name__ == "__main__":
    main()
