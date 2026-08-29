"""Shared result helpers for live enrichment adapters."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def unresolved(provider: str, reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "status": "unresolved",
        "provider": provider,
        "reason": reason,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    }


def verified(provider: str, source: str, payload: Any, **extra: Any) -> dict[str, Any]:
    return {
        "status": "verified",
        "provider": provider,
        "source": source,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
        **extra,
    }

