from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rental_buddy.board import BoardError, claim_task, load_board, review_task, update_task


ROOT = Path(__file__).resolve().parents[1]


class BoardTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.board_path = Path(temporary.name) / "project.board.json"
        source = ROOT / "harness/state/project.board.json"
        self.board_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    def test_claim_update_and_peer_review(self) -> None:
        initial = load_board(self.board_path)
        result = claim_task(
            "task-rental-engine-validation", "participant-1", initial["revision"],
            "participant-1-test-session", "participant-1-laptop", self.board_path,
        )
        claim_id = result["claim"]["claim_id"]
        revision = result["board_revision"]
        update = update_task(
            "task-rental-engine-validation", "participant-1", claim_id,
            revision, "ready_for_review", "Validated demo cases", self.board_path,
        )
        review = review_task(
            "task-rental-engine-validation", "participant-2", update["board_revision"],
            "PASS", "Independent checks passed", self.board_path,
        )
        self.assertEqual(review["decision"], "PASS")
        board = load_board(self.board_path)
        task = next(item for item in board["tasks"] if item["id"] == "task-rental-engine-validation")
        self.assertEqual(task["status"], "passing")

    def test_stale_revision_rejected(self) -> None:
        initial = load_board(self.board_path)
        claim_task("task-rental-engine-validation", "participant-1", initial["revision"], path=self.board_path)
        with self.assertRaises(BoardError):
            claim_task("task-location-enrichment", "participant-2", initial["revision"], path=self.board_path)

    def test_builder_cannot_review_own_task(self) -> None:
        initial = load_board(self.board_path)
        result = claim_task("task-rental-engine-validation", "participant-1", initial["revision"], path=self.board_path)
        update = update_task(
            "task-rental-engine-validation", "participant-1", result["claim"]["claim_id"],
            result["board_revision"], "ready_for_review", "Done", self.board_path,
        )
        with self.assertRaises(BoardError):
            review_task(
                "task-rental-engine-validation", "participant-1", update["board_revision"],
                "PASS", "Self review", self.board_path,
            )


if __name__ == "__main__":
    unittest.main()

