from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from rental_buddy import school_store


ROOT = Path(__file__).resolve().parents[1]
SCHOOL_DB = ROOT / "artifacts" / "school-education-locations" / "school_locations.db"


def _location(_: str) -> dict:
    return {
        "status": "verified",
        "provider": "test_locations",
        "latitude": 1.3500,
        "longitude": 103.8000,
        "checked_at": "2026-08-29T00:00:00+00:00",
    }


class SchoolMapStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = Path(self.temporary.name) / "schools.db"
        with sqlite3.connect(self.database) as connection:
            connection.execute(
                "CREATE TABLE school_locations ("
                "location_id TEXT PRIMARY KEY, institution_name TEXT, institution_category TEXT,"
                "education_level TEXT, address TEXT, postal_code TEXT, latitude REAL, longitude REAL,"
                "location_status TEXT, coordinate_provider TEXT, address_source_url TEXT,"
                "coordinate_source_url TEXT, checked_at TEXT)"
            )
            rows = [
                ("near", "Nearby Primary", "primary_school", "primary", "1 Near Rd", "100001",
                 1.3510, 103.8000, "verified", "OneMap Search", "https://example/a", "https://example/c", "2026-08-29T01:00:00+00:00"),
                ("far", "Far Polytechnic", "polytechnic", "post_secondary", "2 Far Rd", "100002",
                 1.3600, 103.8000, "verified", "OneMap Search", "https://example/b", "https://example/d", "2026-08-29T02:00:00+00:00"),
                ("bad", "Unresolved School", "primary_school", "primary", "3 Bad Rd", "100003",
                 1.3501, 103.8000, "unresolved", "OneMap Search", "https://example/e", "https://example/f", "2026-08-29T03:00:00+00:00"),
            ]
            connection.executemany(
                "INSERT INTO school_locations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows,
            )

    def test_returns_verified_nearest_schools_with_truth_metadata(self) -> None:
        now = datetime(2026, 8, 29, 4, 0, tzinfo=timezone.utc)
        result = school_store.schools_for_project(
            "an arbitrary project", database_path=self.database, locate=_location,
            radius_m=2000, limit=30, now=now,
        )
        schools = result["schools"]
        self.assertEqual(result["project"], "AN ARBITRARY PROJECT")
        self.assertEqual([item["location_id"] for item in schools["items"]], ["near", "far"])
        self.assertEqual(schools["dataset_rows"], 2)
        self.assertEqual(schools["dataset_checked_at"], "2026-08-29T02:00:00+00:00")
        self.assertEqual(schools["ranking_semantics"], "nearest_only_not_quality")
        self.assertEqual(schools["distance_semantics"], "straight_line_only_not_travel_time")
        self.assertEqual(schools["operational_status"], "not_checked")
        self.assertEqual(schools["items"][0]["address"], "1 Near Rd")
        self.assertEqual(schools["items"][0]["straight_line_distance_m"], 111)

    def test_radius_and_limit_are_enforced(self) -> None:
        result = school_store.schools_for_project(
            "test", database_path=self.database, locate=_location, radius_m=500, limit=1,
        )
        self.assertEqual([item["location_id"] for item in result["schools"]["items"]], ["near"])

    def test_unresolved_project_does_not_open_the_school_database(self) -> None:
        with mock.patch("rental_buddy.school_store.sqlite3.connect") as connect:
            result = school_store.schools_for_project(
                "unknown", database_path=self.database,
                locate=lambda _: {"status": "unresolved", "provider": "test", "reason": "not_found"},
            )
        connect.assert_not_called()
        self.assertEqual(result["schools"]["reason"], "project_location_unresolved")
        self.assertEqual(result["schools"]["items"], [])

    def test_missing_snapshot_is_explicitly_unresolved(self) -> None:
        result = school_store.schools_for_project(
            "test", database_path=Path(self.temporary.name) / "missing.db", locate=_location,
        )
        self.assertEqual(result["schools"]["status"], "unresolved")
        self.assertEqual(result["schools"]["reason"], "school_snapshot_unavailable")

    def test_committed_snapshot_serves_real_categories(self) -> None:
        result = school_store.schools_for_project("1 CANBERRA", database_path=SCHOOL_DB)
        schools = result["schools"]
        self.assertEqual(schools["status"], "verified")
        self.assertEqual(schools["dataset_rows"], 358)
        self.assertTrue(schools["items"])
        self.assertTrue(all(item["straight_line_distance_m"] <= 3000 for item in schools["items"]))
        self.assertTrue(all(item["address"] and item["postal_code"] for item in schools["items"]))


if __name__ == "__main__":
    unittest.main()
