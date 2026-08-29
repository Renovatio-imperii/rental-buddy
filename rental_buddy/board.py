"""A tiny revision-safe JSON coordinator for three or four hackathon participants."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .config import board_path


class BoardError(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def load_board(path: Path | None = None) -> dict[str, Any]:
    target = path or board_path()
    if not target.exists():
        raise BoardError(f"Board not found: {target}")
    with target.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def _mutate(
    expected_revision: int,
    operation: Callable[[dict[str, Any]], Any],
    path: Path | None = None,
) -> tuple[dict[str, Any], Any]:
    target = path or board_path()
    lock_path = target.with_suffix(target.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        board = load_board(target)
        if int(board.get("revision", -1)) != int(expected_revision):
            raise BoardError(
                f"Stale board revision: expected {expected_revision}, current {board.get('revision')}"
            )
        result = operation(board)
        board["revision"] = int(board["revision"]) + 1
        board["updated_at"] = _iso()
        _atomic_write(target, board)
        return board, result


def _participant(board: dict[str, Any], participant_id: str) -> dict[str, Any]:
    for participant in board.get("participants", []):
        if participant.get("id") == participant_id:
            return participant
    raise BoardError(f"Unknown participant: {participant_id}")


def _task(board: dict[str, Any], task_id: str) -> dict[str, Any]:
    for task in board.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise BoardError(f"Unknown task: {task_id}")


def _event(board: dict[str, Any], event_type: str, participant_id: str, task_id: str) -> None:
    events = board.setdefault("recent_events", [])
    events.append({
        "event_id": str(uuid.uuid4()),
        "revision": int(board.get("revision", 0)) + 1,
        "type": event_type,
        "participant_id": participant_id,
        "session_id": "coordinator-api",
        "task_id": task_id,
        "occurred_at": _iso(),
    })
    del events[:-100]


def claim_task(
    task_id: str,
    participant_id: str,
    expected_revision: int,
    session_id: str | None = None,
    machine_id: str | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    def operation(board: dict[str, Any]) -> dict[str, Any]:
        participant = _participant(board, participant_id)
        task = _task(board, task_id)
        if participant.get("active_task_id"):
            raise BoardError(f"{participant_id} already has active task {participant['active_task_id']}")
        if task.get("status") != "ready" or task.get("claim"):
            raise BoardError(f"Task {task_id} is not available to claim")
        lease_seconds = int(board.get("policy", {}).get("default_lease_seconds", 1800))
        claim = {
            "claim_id": str(uuid.uuid4()),
            "participant_id": participant_id,
            "session_id": session_id or f"{participant_id}-session",
            "machine_id": machine_id or participant["machine_ids"][0],
            "sandbox_id": None,
            "base_revision": int(board["revision"]),
            "claimed_at": _iso(),
            "lease_expires_at": _iso(_now() + timedelta(seconds=lease_seconds)),
            "last_heartbeat_at": _iso(),
        }
        task["claim"] = claim
        task["status"] = "claimed"
        task["owner_participant_id"] = participant_id
        task["builder_participant_id"] = participant_id
        task["updated_at"] = _iso()
        participant["active_task_id"] = task_id
        participant["status"] = "online"
        participant["last_seen_at"] = _iso()
        _event(board, "task_claimed", participant_id, task_id)
        return claim

    board, claim = _mutate(expected_revision, operation, path)
    return {"board_revision": board["revision"], "task_id": task_id, "claim": claim}


def update_task(
    task_id: str,
    participant_id: str,
    claim_id: str,
    expected_revision: int,
    status: str,
    summary: str = "",
    path: Path | None = None,
) -> dict[str, Any]:
    allowed = {"in_progress", "ready_for_review", "blocked", "needs_human"}
    if status not in allowed:
        raise BoardError(f"Unsupported builder status: {status}")

    def operation(board: dict[str, Any]) -> None:
        participant = _participant(board, participant_id)
        task = _task(board, task_id)
        claim = task.get("claim") or {}
        if claim.get("participant_id") != participant_id or claim.get("claim_id") != claim_id:
            raise BoardError("Claim identity or ID does not match")
        if status == "ready_for_review" and task.get("status") not in {"claimed", "in_progress", "blocked"}:
            raise BoardError(f"Task {task_id} cannot enter review from {task.get('status')}")
        task["status"] = status
        task["updated_at"] = _iso()
        task["latest_result"] = {
            "summary": summary,
            "risks": [],
            "artifact_ids": [],
            "updated_at": _iso(),
        } if summary else task.get("latest_result")
        participant["last_seen_at"] = _iso()
        if status in {"ready_for_review", "blocked", "needs_human"}:
            participant["active_task_id"] = None
            participant["status"] = "online"
        _event(board, f"task_{status}", participant_id, task_id)

    board, _ = _mutate(expected_revision, operation, path)
    return {"board_revision": board["revision"], "task_id": task_id, "status": status}


def review_task(
    task_id: str,
    reviewer_participant_id: str,
    expected_revision: int,
    decision: str,
    summary: str,
    path: Path | None = None,
) -> dict[str, Any]:
    if decision not in {"PASS", "BLOCK", "NEEDS_HUMAN"}:
        raise BoardError("Review decision must be PASS, BLOCK, or NEEDS_HUMAN")

    def operation(board: dict[str, Any]) -> None:
        _participant(board, reviewer_participant_id)
        task = _task(board, task_id)
        if task.get("status") != "ready_for_review":
            raise BoardError(f"Task {task_id} is not ready for review")
        if task.get("builder_participant_id") == reviewer_participant_id:
            raise BoardError("Builder and reviewer must be different participants")
        task["reviewer_participant_id"] = reviewer_participant_id
        task["review"] = {"decision": decision, "summary": summary, "reviewed_at": _iso()}
        task["status"] = {"PASS": "passing", "BLOCK": "blocked", "NEEDS_HUMAN": "needs_human"}[decision]
        task["updated_at"] = _iso()
        _event(board, f"review_{decision.lower()}", reviewer_participant_id, task_id)

    board, _ = _mutate(expected_revision, operation, path)
    return {"board_revision": board["revision"], "task_id": task_id, "decision": decision}


def integrate_task(
    task_id: str,
    integrator_participant_id: str,
    expected_revision: int,
    integration_commit: str,
    path: Path | None = None,
) -> dict[str, Any]:
    def operation(board: dict[str, Any]) -> None:
        _participant(board, integrator_participant_id)
        task = _task(board, task_id)
        if task.get("status") != "passing":
            raise BoardError(f"Task {task_id} has not passed review")
        task["integrator_participant_id"] = integrator_participant_id
        task["integration_commit"] = integration_commit
        task["status"] = "integrated"
        task["claim"] = None
        task["updated_at"] = _iso()
        _event(board, "task_integrated", integrator_participant_id, task_id)

    board, _ = _mutate(expected_revision, operation, path)
    return {"board_revision": board["revision"], "task_id": task_id, "status": "integrated"}


def release_task(
    task_id: str,
    released_by_participant_id: str,
    expected_revision: int,
    reason: str = "",
    path: Path | None = None,
) -> dict[str, Any]:
    """Return a stalled task to the ready pool and clear its claim.

    Without this the coordinator has no way out of ``needs_human`` or
    ``blocked``: ``claim_task`` insists on status ``ready`` with no claim, so a
    task whose builder stepped away stays pinned to them forever and the only
    remedy is hand-editing the board file the policy protects. Releasing is
    deliberately narrow. A task someone is actively building is refused until
    its lease expires, so this recovers abandoned work rather than seizing live
    work. The prior ``latest_result`` is preserved because it usually carries
    the handoff note explaining why the task stalled.
    """

    def operation(board: dict[str, Any]) -> dict[str, Any]:
        _participant(board, released_by_participant_id)
        task = _task(board, task_id)
        claim = task.get("claim") or {}
        status = task.get("status")
        if status in {"ready", "backlog", "integrated"}:
            raise BoardError(f"Task {task_id} is not held by anyone (status {status})")
        if status not in {"needs_human", "blocked"}:
            expires = claim.get("lease_expires_at")
            if expires and _now() < datetime.fromisoformat(expires):
                raise BoardError(
                    f"Task {task_id} is actively claimed until {expires}; its builder must stop first"
                )
        holder_id = claim.get("participant_id")
        if holder_id:
            holder = _participant(board, holder_id)
            if holder.get("active_task_id") == task_id:
                holder["active_task_id"] = None
                holder["status"] = "online"
        task["claim"] = None
        task["status"] = "ready"
        task["owner_participant_id"] = None
        task["builder_participant_id"] = None
        task["handoff_count"] = int(task.get("handoff_count", 0)) + 1
        task["updated_at"] = _iso()
        _event(board, "task_released", released_by_participant_id, task_id)
        return {"released_from": status, "previous_holder": holder_id, "reason": reason}

    board, detail = _mutate(expected_revision, operation, path)
    return {"board_revision": board["revision"], "task_id": task_id, "status": "ready", **detail}
