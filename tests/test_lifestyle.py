"""Fixtures for the lifestyle filters.

The central rule under test: a provider failure must stay distinguishable from a
genuine filter failure, and must never silently remove a candidate.
"""

from __future__ import annotations

import unittest

from rental_buddy.lifestyle import (
    FAIL,
    PASS,
    UNEVALUABLE,
    apply_filters,
    describe_filters,
    evaluate_candidate,
    parse_preferences,
)


def candidate(**overrides) -> dict:
    base = {
        "candidate_id": "rent-estimate-1",
        "building": "TEST TOWERS",
        "unit_profile": {"size_sqft": 900, "bedrooms": "2"},
        "commute": {"status": "not_enriched"},
        "nearby": {"status": "not_enriched"},
        "reasons": [],
        "warnings": [],
    }
    base.update(overrides)
    return base


def verified_nearby(**buckets) -> dict:
    return {
        "status": "verified",
        "provider": "overpass_openstreetmap",
        "bus_stops": [],
        "mrt_stations": [],
        "groceries": [],
        "schools": [],
        **buckets,
    }


class PreferenceParsingTests(unittest.TestCase):
    def test_unknown_and_empty_values_are_dropped(self) -> None:
        parsed = parse_preferences({
            "grocery_within_m": "500",
            "vibe": "quiet",          # not a defined filter
            "mrt_within_m": "",
            "bus_within_m": None,
            "min_sqft": "0",          # non-positive
            "max_commute_minutes": "abc",
        })
        self.assertEqual(parsed, {"grocery_within_m": 500})

    def test_every_filter_documents_itself(self) -> None:
        for definition in describe_filters():
            for field in ("key", "label", "unit", "source", "measure", "unknown_data_policy"):
                self.assertTrue(definition.get(field), f"{definition['key']} missing {field}")


class DistanceFilterTests(unittest.TestCase):
    def test_grocery_within_limit_passes(self) -> None:
        c = candidate(nearby=verified_nearby(groceries=[{"name": "FairPrice", "straight_line_distance_m": 166}]))
        checks = evaluate_candidate(c, {"grocery_within_m": 500})["checks"]
        self.assertEqual(checks[0]["verdict"], PASS)
        self.assertIn("straight line", checks[0]["explanation"])

    def test_grocery_outside_limit_fails_with_the_nearest_named(self) -> None:
        c = candidate(nearby=verified_nearby(groceries=[
            {"name": "Giant", "straight_line_distance_m": 640},
            {"name": "Sheng Siong", "straight_line_distance_m": 718},
        ]))
        check = evaluate_candidate(c, {"grocery_within_m": 500})["checks"][0]
        self.assertEqual(check["verdict"], FAIL)
        self.assertIn("Giant", check["explanation"])

    def test_provider_failure_is_unevaluable_not_failure(self) -> None:
        c = candidate(nearby={"status": "unresolved", "reason": "http_429"})
        check = evaluate_candidate(c, {"grocery_within_m": 500})["checks"][0]
        self.assertEqual(check["verdict"], UNEVALUABLE)
        self.assertIn("http_429", check["explanation"])

    def test_lane_never_run_is_unevaluable(self) -> None:
        check = evaluate_candidate(candidate(), {"mrt_within_m": 800})["checks"][0]
        self.assertEqual(check["verdict"], UNEVALUABLE)
        self.assertIn("not run", check["explanation"])

    def test_provider_returned_nothing_is_a_real_failure(self) -> None:
        c = candidate(nearby=verified_nearby(mrt_stations=[]))
        check = evaluate_candidate(c, {"mrt_within_m": 800})["checks"][0]
        self.assertEqual(check["verdict"], FAIL)
        self.assertIn("search radius", check["explanation"])

    def test_amenity_without_a_distance_is_unevaluable(self) -> None:
        c = candidate(nearby=verified_nearby(bus_stops=[{"name": "Stop with no distance"}]))
        check = evaluate_candidate(c, {"bus_within_m": 300})["checks"][0]
        self.assertEqual(check["verdict"], UNEVALUABLE)


class CommuteFilterTests(unittest.TestCase):
    def test_verified_route_within_limit(self) -> None:
        c = candidate(commute={"status": "verified", "minutes": 17.7, "mode": "driving"})
        check = evaluate_candidate(c, {"max_commute_minutes": 20})["checks"][0]
        self.assertEqual(check["verdict"], PASS)
        self.assertIn("driving", check["explanation"])

    def test_verified_route_over_limit_fails(self) -> None:
        c = candidate(commute={"status": "verified", "minutes": 21.9, "mode": "driving"})
        self.assertEqual(evaluate_candidate(c, {"max_commute_minutes": 20})["checks"][0]["verdict"], FAIL)

    def test_unresolved_route_is_unevaluable(self) -> None:
        c = candidate(commute={"status": "unresolved", "reason": "network_SSLError"})
        check = evaluate_candidate(c, {"max_commute_minutes": 20})["checks"][0]
        self.assertEqual(check["verdict"], UNEVALUABLE)
        self.assertIn("network_SSLError", check["explanation"])


class RestaurantFilterTests(unittest.TestCase):
    def test_enough_places_passes(self) -> None:
        c = candidate(restaurants={"status": "verified", "places": [{"name": f"P{i}"} for i in range(12)]})
        self.assertEqual(evaluate_candidate(c, {"min_restaurants": 10})["checks"][0]["verdict"], PASS)

    def test_too_few_places_fails(self) -> None:
        c = candidate(restaurants={"status": "verified", "places": [{"name": "Only one"}]})
        self.assertEqual(evaluate_candidate(c, {"min_restaurants": 10})["checks"][0]["verdict"], FAIL)

    def test_food_lane_absent_is_unevaluable(self) -> None:
        self.assertEqual(
            evaluate_candidate(candidate(), {"min_restaurants": 10})["checks"][0]["verdict"], UNEVALUABLE)


class SizeAndBedroomFilterTests(unittest.TestCase):
    def test_size_and_bedrooms(self) -> None:
        c = candidate()
        checks = evaluate_candidate(c, {"min_sqft": 600, "bedrooms": 2})["checks"]
        self.assertEqual([check["verdict"] for check in checks], [PASS, PASS])
        checks = evaluate_candidate(c, {"min_sqft": 1200, "bedrooms": 3})["checks"]
        self.assertEqual([check["verdict"] for check in checks], [FAIL, FAIL])

    def test_missing_profile_fields_are_unevaluable(self) -> None:
        c = candidate(unit_profile={})
        checks = evaluate_candidate(c, {"min_sqft": 600, "bedrooms": 2})["checks"]
        self.assertEqual([check["verdict"] for check in checks], [UNEVALUABLE, UNEVALUABLE])


class ApplyFiltersTests(unittest.TestCase):
    def _result(self) -> dict:
        return {
            "candidates": [
                candidate(candidate_id="passes",
                          nearby=verified_nearby(groceries=[{"name": "FairPrice", "straight_line_distance_m": 166}])),
                candidate(candidate_id="fails",
                          nearby=verified_nearby(groceries=[{"name": "Giant", "straight_line_distance_m": 900}])),
                candidate(candidate_id="unknown", nearby={"status": "unresolved", "reason": "timeout"}),
            ],
            "summary": {},
            "provenance": {},
        }

    def test_keep_policy_retains_unevaluable_with_a_warning(self) -> None:
        result = apply_filters(self._result(), {"grocery_within_m": 500}, unknown_policy="keep")
        ids = [c["candidate_id"] for c in result["candidates"]]
        self.assertEqual(ids, ["passes", "unknown"])
        unknown = result["candidates"][1]
        self.assertTrue(any("missing evidence, not a passing result" in w for w in unknown["warnings"]))
        summary = result["summary"]["lifestyle_filters"]
        self.assertEqual(summary["candidates_removed_failed"], 1)
        self.assertEqual(summary["candidates_removed_unevaluable"], 0)

    def test_exclude_policy_drops_unevaluable_but_reports_it(self) -> None:
        result = apply_filters(self._result(), {"grocery_within_m": 500}, unknown_policy="exclude")
        self.assertEqual([c["candidate_id"] for c in result["candidates"]], ["passes"])
        summary = result["summary"]["lifestyle_filters"]
        self.assertEqual(summary["candidates_removed_unevaluable"], 1)
        self.assertEqual(summary["candidates_removed_failed"], 1)

    def test_passing_checks_are_explained_on_the_candidate(self) -> None:
        result = apply_filters(self._result(), {"grocery_within_m": 500})
        self.assertTrue(any("Supermarket nearby" in reason for reason in result["candidates"][0]["reasons"]))

    def test_definitions_travel_with_the_result(self) -> None:
        result = apply_filters(self._result(), {"grocery_within_m": 500})
        keys = [d["key"] for d in result["provenance"]["lifestyle_filter_definitions"]]
        self.assertIn("grocery_within_m", keys)

    def test_no_preferences_leaves_the_result_untouched(self) -> None:
        result = apply_filters(self._result(), {})
        self.assertEqual(len(result["candidates"]), 3)
        self.assertNotIn("lifestyle_filters", result["summary"])

    def test_bad_policy_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            apply_filters(self._result(), {"grocery_within_m": 500}, unknown_policy="drop_silently")


if __name__ == "__main__":
    unittest.main()
