"""Shared paths and environment configuration."""

from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RENT_DB = PROJECT_ROOT / "data" / "runtime" / "rental_intelligence.db"
DEFAULT_BUILDINGS_DB = PROJECT_ROOT / "data" / "runtime" / "building_profiles_seed.db"
DEFAULT_BOARD_PATH = PROJECT_ROOT / "harness" / "state" / "project.board.json"
DEFAULT_STATIC_DIR = PROJECT_ROOT / "app" / "static"
DEFAULT_RESTAURANT_CACHE_DB = PROJECT_ROOT / "artifacts" / "runtime" / "restaurant_cache.db"
DEFAULT_RESTAURANT_SNAPSHOT_DB = PROJECT_ROOT / "artifacts" / "restaurant-discovery" / "singapore_food_places.db"
DEFAULT_SCHOOL_LOCATIONS_DB = PROJECT_ROOT / "artifacts" / "school-education-locations" / "school_locations.db"


def env_path(name: str, default: Path) -> Path:
    value = os.getenv(name)
    return Path(value).expanduser().resolve() if value else default


def rent_db_path() -> Path:
    return env_path("RENTAL_BUDDY_RENT_DB", DEFAULT_RENT_DB)


def buildings_db_path() -> Path:
    return env_path("RENTAL_BUDDY_BUILDINGS_DB", DEFAULT_BUILDINGS_DB)


def board_path() -> Path:
    return env_path("RENTAL_BUDDY_BOARD_PATH", DEFAULT_BOARD_PATH)


def restaurant_cache_path() -> Path:
    return env_path("RENTAL_BUDDY_RESTAURANT_CACHE_DB", DEFAULT_RESTAURANT_CACHE_DB)


def restaurant_snapshot_path() -> Path:
    return env_path("RENTAL_BUDDY_RESTAURANT_SNAPSHOT_DB", DEFAULT_RESTAURANT_SNAPSHOT_DB)


def school_locations_path() -> Path:
    return env_path("RENTAL_BUDDY_SCHOOL_LOCATIONS_DB", DEFAULT_SCHOOL_LOCATIONS_DB)


def load_env_file(path: Path | None = None) -> list[str]:
    """Read KEY=value lines from .env into the environment.

    The service is deliberately dependency-free, so there is no dotenv library
    to do this. Without it a key sitting in .env never reaches the process and
    the browser is told no key is configured. Real environment variables always
    win, so an explicitly exported value is never overwritten.
    """
    target = path or (PROJECT_ROOT / ".env")
    if not target.exists():
        return []
    loaded = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
