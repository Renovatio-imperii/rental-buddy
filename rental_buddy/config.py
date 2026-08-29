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
