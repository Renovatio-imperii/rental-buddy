#!/usr/bin/env python3
"""Zero-dependency verification of the portable folder."""

from __future__ import annotations

import gzip
import json
import sqlite3
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "START_HERE.md",
    "PROJECT.md",
    "AGENTS.md",
    "TEAM_AGENT_PROMPT.md",
    "contracts/rental-buddy-result.schema.json",
    "contracts/project-board.schema.json",
    "data/runtime/rental_intelligence.db",
    "data/source/ura_rentals_history.db.gz",
    "harness/state/project.board.json",
    "rental_buddy/engine.py",
    "rental_buddy/server.py",
]


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def main() -> None:
    for relative in REQUIRED:
        if not (ROOT / relative).exists():
            fail(f"missing {relative}")

    board = json.loads((ROOT / "harness/state/project.board.json").read_text(encoding="utf-8"))
    task_ids = [task["id"] for task in board["tasks"]]
    if len(task_ids) != len(set(task_ids)):
        fail("duplicate task IDs")
    if len(board["participants"]) not in {3, 4}:
        fail("board must contain three or four participants")

    db = ROOT / "data/runtime/rental_intelligence.db"
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as connection:
        estimate_count = connection.execute("SELECT COUNT(*) FROM project_unit_rent_estimates").fetchone()[0]
        project_count = connection.execute("SELECT COUNT(DISTINCT normalized_project) FROM project_unit_rent_estimates").fetchone()[0]
    if estimate_count < 24000 or project_count < 2300:
        fail("rental intelligence database is unexpectedly incomplete")

    with gzip.open(ROOT / "data/source/ura_rentals_history.db.gz", "rb") as handle:
        if not handle.read(16).startswith(b"SQLite format 3"):
            fail("compressed historical rental database is invalid")

    sys.path.insert(0, str(ROOT))
    from rental_buddy.engine import RentalSearch, recommend

    result = recommend(RentalSearch(3500, 600, workplace="SGInnovate", maximum_commute_minutes=20, limit=4))
    if len(result["candidates"]) != 4:
        fail("baseline search did not return four candidates")
    for candidate in result["candidates"]:
        if candidate["availability"]["status"] != "not_checked":
            fail("baseline fabricated an availability state")
        if candidate["commute"]["status"] != "not_enriched":
            fail("baseline fabricated a commute state")
        if candidate["rental_evidence"]["latest_contract_month"] < "2025-01":
            fail("baseline included stale rental evidence")

    print(f"PASS: portable package verified ({estimate_count:,} estimates, {project_count:,} projects, {len(result['candidates'])} demo candidates)")


if __name__ == "__main__":
    main()

