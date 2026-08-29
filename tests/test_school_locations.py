import csv
import re
import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts" / "school-education-locations"


class SchoolLocationArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ARTIFACTS / "school_locations.csv").open(encoding="utf-8") as handle:
            cls.rows = list(csv.DictReader(handle))

    def test_expected_coverage_and_categories(self):
        self.assertGreaterEqual(len(self.rows), 350)
        categories = {row["institution_category"] for row in self.rows}
        self.assertTrue({
            "primary_school", "secondary_school", "pre_university", "mixed_level_school",
            "polytechnic", "ite_college", "autonomous_university",
        }.issubset(categories))

    def test_required_fields_and_stable_ids(self):
        ids = []
        for row in self.rows:
            ids.append(row["location_id"])
            self.assertTrue(row["institution_name"])
            self.assertTrue(row["address"])
            self.assertRegex(row["postal_code"], r"^\d{6}$")
            self.assertTrue(row["address_source_url"].startswith("https://"))
            self.assertTrue(row["coordinate_source_url"].startswith("https://"))
            self.assertTrue(row["checked_at"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_verified_coordinates_are_inside_singapore(self):
        unresolved = []
        for row in self.rows:
            if row["location_status"] != "verified":
                unresolved.append(row["location_id"])
                continue
            self.assertGreaterEqual(float(row["latitude"]), 1.15)
            self.assertLessEqual(float(row["latitude"]), 1.50)
            self.assertGreaterEqual(float(row["longitude"]), 103.55)
            self.assertLessEqual(float(row["longitude"]), 104.15)
            self.assertEqual(row["coordinate_provider"], "OneMap Search")
        with (ARTIFACTS / "unresolved_locations.csv").open(encoding="utf-8") as handle:
            isolated = [row["location_id"] for row in csv.DictReader(handle)]
        self.assertEqual(sorted(unresolved), sorted(isolated))

    def test_csv_and_sqlite_agree(self):
        with sqlite3.connect(ARTIFACTS / "school_locations.db") as connection:
            count, unique_ids, verified = connection.execute(
                "SELECT COUNT(*), COUNT(DISTINCT location_id), "
                "SUM(CASE WHEN location_status = 'verified' THEN 1 ELSE 0 END) FROM school_locations"
            ).fetchone()
            quick_check = connection.execute("PRAGMA quick_check").fetchone()[0]
        self.assertEqual(count, len(self.rows))
        self.assertEqual(unique_ids, len(self.rows))
        self.assertGreaterEqual(verified, 340)
        self.assertEqual(quick_check, "ok")

    def test_handoff_preserves_truth_boundary(self):
        handoff = (ARTIFACTS / "JASPER_HANDOFF.md").read_text(encoding="utf-8")
        self.assertIn("straight-line distance, not walking time", handoff)
        self.assertIn("admission", handoff)
        self.assertNotIn("best school", handoff.lower())


if __name__ == "__main__":
    unittest.main()
