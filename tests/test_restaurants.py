"""Offline contract tests for arbitrary-project restaurant discovery."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from rental_buddy import restaurant_store
from rental_buddy.adapters import restaurants
from rental_buddy.adapters.http import AdapterHTTPError


def _location(project: str) -> dict:
    return {
        "status": "verified",
        "provider": "onemap_project_snapshot",
        "source": "locations.db#project_location_groups",
        "checked_at": "2026-08-29T04:24:06+00:00",
        "latitude": 1.34458,
        "longitude": 103.96354,
        "query": project,
    }


def _provider_result(name: str = "Test Kitchen") -> dict:
    return {
        "status": "verified",
        "provider": "overpass_openstreetmap",
        "source": "https://overpass-api.de/api/interpreter",
        "checked_at": "2026-08-29T05:00:00+00:00",
        "search_radius_m": 1200,
        "requested_limit": 30,
        "distance_semantics": "straight_line_only_not_walking_time",
        "ranking_semantics": "nearest_named_food_places_not_quality_rank",
        "attribution": "© OpenStreetMap contributors",
        "payload": [{
            "provider_place_id": "node/1",
            "name": name,
            "latitude": 1.345,
            "longitude": 103.964,
            "straight_line_distance_m": 72,
            "categories": ["restaurant"],
            "rating": None,
        }],
    }


class RestaurantAdapterTests(unittest.TestCase):
    def test_overpass_returns_named_food_places_sorted_by_distance(self) -> None:
        canned = {"elements": [
            {"type": "node", "id": 2, "lat": 1.350, "lon": 103.970,
             "tags": {"amenity": "restaurant", "name": "Far Food", "cuisine": "thai"}},
            {"type": "way", "id": 3, "center": {"lat": 1.3447, "lon": 103.9637},
             "tags": {"amenity": "food_court", "name": "Near Food", "cuisine": "singaporean;chinese"}},
            {"type": "node", "id": 4, "lat": 1.3448, "lon": 103.9638,
             "tags": {"amenity": "cafe"}},
        ]}
        with mock.patch.object(restaurants, "post_json", return_value=canned):
            result = restaurants._overpass(1.34458, 103.96354, 1200, 30)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["ranking_semantics"], "nearest_named_food_places_not_quality_rank")
        self.assertEqual([item["name"] for item in result["payload"]], ["Near Food", "Far Food"])
        self.assertEqual(result["payload"][0]["provider_place_id"], "way/3")
        self.assertEqual(result["payload"][0]["rating"], None)
        self.assertIn("straight_line", result["distance_semantics"])

    def test_overpass_retries_a_second_public_instance(self) -> None:
        canned = {"elements": [{
            "type": "node", "id": 8, "lat": 1.3447, "lon": 103.9637,
            "tags": {"amenity": "restaurant", "name": "Fallback Food"},
        }]}
        with mock.patch.object(
            restaurants, "post_json",
            side_effect=[AdapterHTTPError("network_ConnectionResetError"), canned],
        ) as request:
            result = restaurants._overpass(1.34458, 103.96354, 1500, 30)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["source"], restaurants.OVERPASS_FALLBACK_ENDPOINT)
        self.assertEqual(result["payload"][0]["name"], "Fallback Food")
        self.assertEqual(request.call_count, 2)

    def test_foursquare_keeps_real_rating_and_coordinates(self) -> None:
        canned = {"results": [{
            "fsq_place_id": "fsq-1",
            "name": "Rated Place",
            "latitude": 1.345,
            "longitude": 103.964,
            "distance": 73,
            "categories": [{"name": "Singaporean Restaurant"}],
            "location": {"formatted_address": "1 Test Road"},
            "rating": 8.9,
            "price": 2,
        }]}
        with mock.patch.object(restaurants, "get_json", return_value=canned):
            result = restaurants._foursquare(1.34458, 103.96354, 1200, 30, "secret")
        item = result["payload"][0]
        self.assertEqual(result["ranking_semantics"], "provider_rating")
        self.assertEqual(item["provider_place_id"], "fsq-1")
        self.assertEqual(item["rating"], 8.9)
        self.assertEqual(item["price_level"], 2)
        self.assertNotIn("secret", str(result))

    def test_missing_foursquare_key_uses_openstreetmap(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(restaurants, "_overpass", return_value=_provider_result()) as fallback, \
                mock.patch.object(restaurants, "_foursquare") as foursquare:
            result = restaurants.nearby_restaurants(1.34458, 103.96354)
        self.assertEqual(result["status"], "verified")
        fallback.assert_called_once()
        foursquare.assert_not_called()

    def test_failed_foursquare_uses_honest_fallback(self) -> None:
        failed = {"status": "unresolved", "provider": "foursquare_places", "reason": "http_429"}
        with mock.patch.dict("os.environ", {"FOURSQUARE_API_KEY": "secret"}, clear=True), \
                mock.patch.object(restaurants, "_foursquare", return_value=failed), \
                mock.patch.object(restaurants, "_overpass", return_value=_provider_result()):
            result = restaurants.nearby_restaurants(1.34458, 103.96354)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["preferred_provider_error"], "http_429")

    def test_two_provider_failures_remain_unresolved(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(restaurants, "post_json", side_effect=AdapterHTTPError("timeout")), \
                mock.patch.object(restaurants, "_snapshot", return_value={
                    "status": "unresolved", "provider": "openstreetmap_snapshot",
                    "reason": "snapshot_not_available",
                }):
            result = restaurants.nearby_restaurants(1.34458, 103.96354)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "timeout")

    def test_countrywide_snapshot_handles_an_arbitrary_project_coordinate(self) -> None:
        result = restaurants._snapshot(1.3433968, 103.9628442, 1500, 30)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["provider"], "openstreetmap_snapshot")
        self.assertEqual(len(result["payload"]), 30)
        self.assertEqual(result["ranking_semantics"], "nearest_named_food_places_not_quality_rank")
        self.assertTrue(all(item["rating"] is None for item in result["payload"]))
        self.assertTrue(all(item["straight_line_distance_m"] <= 1500 for item in result["payload"]))

    def test_live_failure_uses_the_countrywide_snapshot(self) -> None:
        failed = {"status": "unresolved", "provider": "overpass_openstreetmap", "reason": "timeout"}
        snapshot = _provider_result("Snapshot Kitchen")
        snapshot["provider"] = "openstreetmap_snapshot"
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(restaurants, "_overpass", return_value=failed), \
                mock.patch.object(restaurants, "_snapshot", return_value=snapshot):
            result = restaurants.nearby_restaurants(1.34458, 103.96354)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["provider"], "openstreetmap_snapshot")
        self.assertEqual(result["live_provider_error"], "timeout")


class RestaurantStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.cache = Path(self.temporary.name) / "restaurants.db"
        self.now = datetime(2026, 8, 29, 5, 0, tzinfo=timezone.utc)

    def test_arbitrary_project_uses_database_location_then_provider(self) -> None:
        locate = mock.Mock(side_effect=lambda project: _location(project))
        fetch = mock.Mock(return_value=_provider_result())
        result = restaurant_store.discover_for_project(
            "a project never preloaded", cache_path=self.cache, locate=locate, fetch=fetch, now=self.now,
        )
        locate.assert_called_once_with("A PROJECT NEVER PRELOADED")
        fetch.assert_called_once_with(1.34458, 103.96354, 1500, 30)
        self.assertEqual(result["restaurants"]["items"][0]["name"], "Test Kitchen")
        self.assertEqual(result["restaurants"]["cache_state"], "refreshed")

    def test_fresh_cache_avoids_second_provider_call(self) -> None:
        fetch = mock.Mock(return_value=_provider_result())
        first = restaurant_store.discover_for_project(
            "TEST", cache_path=self.cache, locate=_location, fetch=fetch, now=self.now,
        )
        second = restaurant_store.discover_for_project(
            "TEST", cache_path=self.cache, locate=_location, fetch=fetch, now=self.now + timedelta(minutes=1),
        )
        self.assertEqual(first["restaurants"]["cache_state"], "refreshed")
        self.assertEqual(second["restaurants"]["cache_state"], "fresh")
        self.assertEqual(fetch.call_count, 1)

    def test_stale_cache_survives_provider_failure(self) -> None:
        with mock.patch.dict("os.environ", {"RENTAL_BUDDY_RESTAURANT_CACHE_TTL_SECONDS": "60"}, clear=False):
            restaurant_store.discover_for_project(
                "TEST", cache_path=self.cache, locate=_location,
                fetch=mock.Mock(return_value=_provider_result()), now=self.now,
            )
            failed = mock.Mock(return_value={
                "status": "unresolved", "provider": "overpass_openstreetmap",
                "reason": "http_429", "checked_at": "later",
            })
            result = restaurant_store.discover_for_project(
                "TEST", cache_path=self.cache, locate=_location, fetch=failed,
                now=self.now + timedelta(minutes=2),
            )
        self.assertEqual(result["restaurants"]["status"], "verified")
        self.assertEqual(result["restaurants"]["cache_state"], "stale")
        self.assertEqual(result["restaurants"]["refresh_error"], "http_429")

    def test_unresolved_location_never_calls_provider(self) -> None:
        fetch = mock.Mock()
        result = restaurant_store.discover_for_project(
            "UNKNOWN", cache_path=self.cache,
            locate=lambda _: {"status": "unresolved", "provider": "snapshot", "reason": "not_in_snapshot"},
            fetch=fetch,
        )
        fetch.assert_not_called()
        self.assertEqual(result["restaurants"]["reason"], "project_location_unresolved")


if __name__ == "__main__":
    unittest.main()
