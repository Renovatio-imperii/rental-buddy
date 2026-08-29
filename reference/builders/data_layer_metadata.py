"""Generated SQLite metadata helpers."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_SCHEMA_VERSION = "1.0"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_metadata(path: str | Path) -> dict[str, str]:
    raw = str(path)
    if raw.startswith("URA_API:"):
        return {"source_path": raw, "source_db_sha256": "", "source_db_mtime_utc": ""}
    source = Path(path)
    return {
        "source_path": str(source),
        "source_db_sha256": file_sha256(source) if source.exists() else "",
        "source_db_mtime_utc": datetime.fromtimestamp(source.stat().st_mtime, timezone.utc).isoformat() if source.exists() else "",
    }


def write_metadata(conn: sqlite3.Connection, *, schema_version: str = DEFAULT_SCHEMA_VERSION, source: str | Path, extra: dict[str, Any] | None = None) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS __metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    values = {
        "schema_version": schema_version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        **source_metadata(source),
    }
    if extra:
        values.update({key: str(value) for key, value in extra.items()})
    conn.executemany("INSERT OR REPLACE INTO __metadata (key, value) VALUES (?, ?)", sorted(values.items()))
    conn.commit()


def read_metadata(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        return dict(conn.execute("SELECT key, value FROM __metadata").fetchall())
    except sqlite3.Error as exc:
        raise RuntimeError("Generated DB is missing __metadata; rebuild before reading.") from exc


def validate_metadata(conn: sqlite3.Connection, *, expected_schema_version: str = DEFAULT_SCHEMA_VERSION, max_age_days: int | None = None) -> dict[str, str]:
    metadata = read_metadata(conn)
    version = metadata.get("schema_version")
    if version != expected_schema_version:
        raise RuntimeError(f"Generated DB schema mismatch: expected {expected_schema_version}, found {version or 'missing'}")
    if max_age_days is not None:
        generated_at = metadata.get("generated_at")
        if not generated_at:
            raise RuntimeError("Generated DB metadata missing generated_at")
        generated = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        age_days = (datetime.now(timezone.utc) - generated).total_seconds() / 86400
        if age_days > max_age_days:
            raise RuntimeError(f"Generated DB is stale: {age_days:.1f} days old, max {max_age_days}")
    return metadata
