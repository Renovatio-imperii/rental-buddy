#!/usr/bin/env python3
"""Configure participant names and shared URLs before the coordinator starts."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "harness" / "state" / "project.board.json"


def valid_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise argparse.ArgumentTypeError("expected an http or https URL")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="Configure the Rental Buddy kickoff board")
    parser.add_argument("--coordinator-url", required=True, type=valid_url)
    parser.add_argument("--repository-url", required=True, type=valid_url)
    parser.add_argument("--member", action="append", required=True, help="Repeat three or four times in participant order")
    parser.add_argument("--sandbox-id")
    args = parser.parse_args()
    if len(args.member) not in {3, 4}:
        parser.error("provide exactly three or four --member values")

    board = json.loads(BOARD.read_text(encoding="utf-8"))
    board["participants"] = board["participants"][: len(args.member)]
    for index, name in enumerate(args.member):
        board["participants"][index]["display_name"] = name
        board["participants"][index]["status"] = "online"
    board["coordinator"].update({
        "base_url": args.coordinator_url.rstrip("/"),
        "status": "online",
        "sandbox_id": args.sandbox_id,
    })
    board["repository"]["url"] = args.repository_url
    board["project"]["phase"] = "building"
    board["revision"] = int(board["revision"]) + 1
    board["updated_at"] = datetime.now(timezone.utc).isoformat()
    BOARD.write_text(json.dumps(board, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Configured {len(args.member)} participants; board revision {board['revision']}")


if __name__ == "__main__":
    main()

