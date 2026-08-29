from __future__ import annotations

import unittest

from rental_buddy.engine import RentalSearch, database_stats, recommend


class RentalEngineTests(unittest.TestCase):
    def test_packaged_database_has_expected_coverage(self) -> None:
        stats = database_stats()
        self.assertGreaterEqual(stats["estimate_rows"], 24000)
        self.assertGreaterEqual(stats["projects"], 2300)
        self.assertEqual(stats["latest_contract_month"], "2026-07")

    def test_demo_search_returns_distinct_recent_buildings(self) -> None:
        result = recommend(RentalSearch(3500, 600, workplace="SGInnovate", maximum_commute_minutes=20, limit=4))
        self.assertEqual(len(result["candidates"]), 4)
        names = [item["normalized_building"] for item in result["candidates"]]
        self.assertEqual(len(names), len(set(names)))
        for candidate in result["candidates"]:
            evidence = candidate["rental_evidence"]
            self.assertLessEqual(evidence["fair_rent_expected"], 3500)
            self.assertGreaterEqual(candidate["unit_profile"]["size_sqft"], 600)
            self.assertGreaterEqual(evidence["latest_contract_month"], "2025-01")

    def test_unverified_layers_remain_explicit(self) -> None:
        candidate = recommend(RentalSearch(3500, 600, limit=1))["candidates"][0]
        self.assertEqual(candidate["commute"]["status"], "not_enriched")
        self.assertEqual(candidate["nearby"]["status"], "not_enriched")
        self.assertEqual(candidate["availability"]["status"], "not_checked")

    def test_bedroom_filter(self) -> None:
        result = recommend(RentalSearch(3500, 600, bedrooms=2, limit=4))
        self.assertTrue(result["candidates"])
        self.assertTrue(all(item["unit_profile"]["bedrooms"] == 2 for item in result["candidates"]))

    def test_invalid_search_rejected(self) -> None:
        with self.assertRaises(ValueError):
            recommend(RentalSearch(0, 600))


if __name__ == "__main__":
    unittest.main()

