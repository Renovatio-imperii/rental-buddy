from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rental_buddy.board import (BoardError, claim_task, load_board, release_task, review_task,
                                update_task)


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

    def test_release_returns_a_stalled_task_to_the_pool(self) -> None:
        initial = load_board(self.board_path)
        claimed = claim_task(
            "task-rental-engine-validation", "participant-1", initial["revision"], path=self.board_path,
        )
        stalled = update_task(
            "task-rental-engine-validation", "participant-1", claimed["claim"]["claim_id"],
            claimed["board_revision"], "needs_human", "Prework only; handing back", self.board_path,
        )
        released = release_task(
            "task-rental-engine-validation", "participant-2", stalled["board_revision"],
            "Returning to the pool so another participant can build it", self.board_path,
        )
        self.assertEqual(released["released_from"], "needs_human")
        self.assertEqual(released["previous_holder"], "participant-1")

        board = load_board(self.board_path)
        task = next(item for item in board["tasks"] if item["id"] == "task-rental-engine-validation")
        self.assertEqual(task["status"], "ready")
        self.assertIsNone(task["claim"])
        self.assertIsNone(task["builder_participant_id"])
        # The handoff note that explains why it stalled must survive the release.
        self.assertEqual(task["latest_result"]["summary"], "Prework only; handing back")

        # And the whole point: it can now be claimed by someone else.
        reclaimed = claim_task(
            "task-rental-engine-validation", "participant-2", released["board_revision"], path=self.board_path,
        )
        self.assertEqual(reclaimed["claim"]["participant_id"], "participant-2")

    def test_release_refuses_a_live_claim(self) -> None:
        initial = load_board(self.board_path)
        claimed = claim_task(
            "task-rental-engine-validation", "participant-1", initial["revision"], path=self.board_path,
        )
        with self.assertRaises(BoardError):
            release_task(
                "task-rental-engine-validation", "participant-2", claimed["board_revision"],
                "Trying to seize active work", self.board_path,
            )

    def test_release_frees_the_holder_for_another_task(self) -> None:
        initial = load_board(self.board_path)
        claimed = claim_task(
            "task-location-enrichment", "participant-2", initial["revision"], path=self.board_path,
        )
        blocked = update_task(
            "task-location-enrichment", "participant-2", claimed["claim"]["claim_id"],
            claimed["board_revision"], "blocked", "Waiting on credentials", self.board_path,
        )
        released = release_task(
            "task-location-enrichment", "participant-2", blocked["board_revision"], path=self.board_path,
        )
        board = load_board(self.board_path)
        holder = next(item for item in board["participants"] if item["id"] == "participant-2")
        self.assertIsNone(holder["active_task_id"])
        self.assertEqual(released["status"], "ready")

    def test_release_rejects_a_task_nobody_holds(self) -> None:
        initial = load_board(self.board_path)
        with self.assertRaises(BoardError):
            release_task(
                "task-rental-engine-validation", "participant-1", initial["revision"], path=self.board_path,
            )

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

