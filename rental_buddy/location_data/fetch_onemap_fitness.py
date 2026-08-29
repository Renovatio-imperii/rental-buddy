"""Fetch targeted commercial fitness candidates from OneMap Search."""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

SEARCH_URL = "https://www.onemap.gov.sg/api/common/elastic/search"
QUERIES = [
    "gym", "fitness", "yoga", "pilates", "barre", "spin studio",
    "crossfit", "boxing gym", "muay thai", "martial arts", "taekwondo",
    "f45", "bft", "anytime fitness", "fitness first", "virgin active",
    "pure fitness", "pure yoga", "reformer pilates", "dance fitness",
]


def request_page(token: str, query: str, page: int) -> dict:
    params = urllib.parse.urlencode({
        "searchVal": query, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": page,
    })
    request = urllib.request.Request(f"{SEARCH_URL}?{params}", headers={"Authorization": token})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    return {}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get("ONEMAP_TOKEN")
    if not token:
        raise SystemExit("ONEMAP_TOKEN is required")
    candidates, errors = [], []
    for query in QUERIES:
        try:
            first = request_page(token, query, 1)
            pages = int(first.get("totalNumPages") or 1)
            for page in range(1, pages + 1):
                payload = first if page == 1 else request_page(token, query, page)
                for result in payload.get("results", []):
                    candidates.append({"query": query, **result})
                time.sleep(0.12)
        except Exception as exc:
            errors.append({"query": query, "error": str(exc)})
    args.output.write_text(json.dumps({"queries": QUERIES, "candidates": candidates, "errors": errors}, indent=2), encoding="utf-8")
    print(json.dumps({"queries": len(QUERIES), "candidates": len(candidates), "errors": len(errors)}))


if __name__ == "__main__":
    main()
