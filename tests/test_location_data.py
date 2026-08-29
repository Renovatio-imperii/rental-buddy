from __future__ import annotations

import unittest

from rental_buddy.location_data.onemap_buildings import Candidate, ProjectRecord, choose_candidates


class LocationDataTests(unittest.TestCase):
    def candidate(self, **overrides: object) -> Candidate:
        values = {
            "search_value": "1 CANBERRA",
            "block_number": "1",
            "road_name": "CANBERRA DRIVE",
            "building": "1 CANBERRA",
            "address": "1 CANBERRA DRIVE 1 CANBERRA SINGAPORE 768101",
            "postal_code": "768101",
            "latitude": 1.437692,
            "longitude": 103.830278,
        }
        values.update(overrides)
        return Candidate(**values)

    def test_exact_project_and_street_is_verified(self) -> None:
        project = ProjectRecord("1 CANBERRA", "1 CANBERRA", "CANBERRA DRIVE", "27")
        status, accepted, reason = choose_candidates(project, [self.candidate()])
        self.assertEqual(status, "verified")
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0].postal_code, "768101")
        self.assertIn("high_confidence", reason)

    def test_multiple_blocks_for_same_named_project_are_preserved(self) -> None:
        project = ProjectRecord("EXAMPLE RESIDENCES", "EXAMPLE RESIDENCES", "EXAMPLE ROAD", "10")
        first = self.candidate(
            search_value="EXAMPLE RESIDENCES",
            block_number="1",
            road_name="EXAMPLE ROAD",
            building="EXAMPLE RESIDENCES",
            address="1 EXAMPLE ROAD EXAMPLE RESIDENCES SINGAPORE 100001",
            postal_code="100001",
        )
        second = self.candidate(
            search_value="EXAMPLE RESIDENCES",
            block_number="3",
            road_name="EXAMPLE ROAD",
            building="EXAMPLE RESIDENCES",
            address="3 EXAMPLE ROAD EXAMPLE RESIDENCES SINGAPORE 100003",
            postal_code="100003",
            latitude=1.4378,
        )
        status, accepted, _ = choose_candidates(project, [first, second])
        self.assertEqual(status, "verified")
        self.assertEqual({item.postal_code for item in accepted}, {"100001", "100003"})

    def test_generic_project_is_never_geocoded_as_one_building(self) -> None:
        project = ProjectRecord("RESIDENTIAL APARTMENTS", "RESIDENTIAL APARTMENTS", "OUTRAM ROAD", "03")
        status, accepted, reason = choose_candidates(project, [self.candidate()])
        self.assertEqual(status, "unresolved")
        self.assertEqual(accepted, [])
        self.assertEqual(reason, "generic_project_name")

    def test_low_confidence_candidate_is_unresolved(self) -> None:
        project = ProjectRecord("SOME CONDO", "SOME CONDO", "SOME ROAD", "10")
        unrelated = self.candidate(building="OTHER BUILDING", road_name="OTHER ROAD", search_value="OTHER BUILDING")
        status, accepted, reason = choose_candidates(project, [unrelated])
        self.assertEqual(status, "unresolved")
        self.assertEqual(accepted, [])
        self.assertTrue(reason.startswith("low_match_score"))


if __name__ == "__main__":
    unittest.main()
