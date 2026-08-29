"""Offline tests for the live enrichment adapters.

No test performs a network call: HTTP is stubbed with canned provider responses
so the truth rules (verified vs unresolved, no invented facts) are enforced in CI.
"""

from __future__ import annotations

import unittest
from unittest import mock

import json
import sqlite3
import tempfile
from pathlib import Path

from rental_buddy.adapters import amenities, geocoding, local_locations, lta_datamall, onemap, osrm, oxylabs
from rental_buddy.adapters.enrich import enrich_candidate, enrich_result
from rental_buddy.adapters.http import AdapterHTTPError
from rental_buddy.adapters.routing import RouteRequest, route_is_within_limit

ROUTE = RouteRequest(1.30, 103.78, 1.29, 103.85)


def _candidate() -> dict:
    return {
        "candidate_id": "rent-estimate-1",
        "building": "TEST TOWERS",
        "rental_evidence": {"fair_rent_expected": 3200, "source_type": "historical_signed_rent_underwriting"},
        "commute": {"status": "not_enriched", "workplace": "SGInnovate", "maximum_minutes": 20,
                    "minutes": None, "mode": None, "source": None},
        "nearby": {"status": "not_enriched", "bus_stops": [], "mrt_stations": [], "groceries": [], "schools": []},
        "availability": {"status": "not_checked", "active_listing_count": None, "checked_at": None, "source": None},
        "reasons": [],
        "warnings": [],
    }


def _verified_geocode(query: str) -> dict:
    return {"status": "verified", "provider": "test", "source": "test://geocode", "checked_at": "t",
            "latitude": 1.30, "longitude": 103.78, "payload": {}, "query": query}


class RouteLimitTests(unittest.TestCase):
    def test_unresolved_route_is_never_a_verdict(self) -> None:
        self.assertIsNone(route_is_within_limit({"status": "unresolved"}, 20))
        self.assertIsNone(route_is_within_limit({"status": "verified", "duration_minutes": None}, 20))

    def test_verified_route_enforces_limit(self) -> None:
        self.assertTrue(route_is_within_limit({"status": "verified", "duration_minutes": 19.0}, 20))
        self.assertFalse(route_is_within_limit({"status": "verified", "duration_minutes": 21.0}, 20))


class OsrmTests(unittest.TestCase):
    def test_parses_real_shaped_response(self) -> None:
        canned = {"code": "Ok", "routes": [{"duration": 1156.9, "distance": 12564.3}]}
        with mock.patch.object(osrm, "get_json", return_value=canned):
            result = osrm.route(ROUTE, mode="driving")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["duration_minutes"], 19.3)
        self.assertEqual(result["mode"], "driving")
        self.assertEqual(result["payload"]["distance_km"], 12.56)

    def test_network_failure_is_unresolved(self) -> None:
        with mock.patch.object(osrm, "get_json", side_effect=AdapterHTTPError("timeout")):
            result = osrm.route(ROUTE)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "timeout")

    def test_no_route_is_unresolved_not_false(self) -> None:
        with mock.patch.object(osrm, "get_json", return_value={"code": "NoRoute", "routes": []}):
            result = osrm.route(ROUTE)
        self.assertEqual(result["status"], "unresolved")


class OneMapTests(unittest.TestCase):
    def test_missing_credentials_is_unresolved(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            onemap._token_cache.clear()
            result = onemap.public_transport_route(ROUTE)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "missing_credentials")

    def test_parses_itinerary(self) -> None:
        canned = {"plan": {"itineraries": [{"duration": 1800, "transfers": 1, "walkDistance": 400}]}}
        with mock.patch.dict("os.environ", {"ONEMAP_TOKEN": "tok"}), \
                mock.patch.object(onemap, "get_json", return_value=canned):
            result = onemap.public_transport_route(ROUTE)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["duration_minutes"], 30.0)
        self.assertEqual(result["mode"], "public_transport")


class GeocodingTests(unittest.TestCase):
    def test_nominatim_parse(self) -> None:
        canned = [{"lat": "1.2881219", "lon": "103.8476030", "display_name": "SGInnovate, Singapore"}]
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(geocoding, "get_json", return_value=canned):
            onemap._token_cache.clear()
            result = geocoding.geocode("SGInnovate")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["provider"], "nominatim_openstreetmap")
        self.assertAlmostEqual(result["latitude"], 1.2881219)

    def test_no_match_is_unresolved(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(geocoding, "get_json", return_value=[]):
            onemap._token_cache.clear()
            result = geocoding.geocode("NOWHERE PLACE XYZ")
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "no_match")


class AmenitiesTests(unittest.TestCase):
    def test_buckets_sorted_and_labelled_straight_line(self) -> None:
        canned = {"elements": [
            {"type": "node", "id": 1, "lat": 1.301, "lon": 103.781,
             "tags": {"highway": "bus_stop", "name": "Far Stop"}},
            {"type": "node", "id": 2, "lat": 1.3001, "lon": 103.7801,
             "tags": {"highway": "bus_stop", "name": "Near Stop"}},
            {"type": "node", "id": 3, "lat": 1.3005, "lon": 103.7805,
             "tags": {"railway": "station", "station": "subway", "name": "Test MRT"}},
            {"type": "way", "id": 4, "center": {"lat": 1.3002, "lon": 103.7802},
             "tags": {"shop": "supermarket", "name": "Test Mart"}},
            {"type": "node", "id": 5, "lat": 1.3003, "lon": 103.7803,
             "tags": {"amenity": "school", "name": "Test Primary"}},
        ]}
        with mock.patch.object(amenities, "post_json", return_value=canned):
            result = amenities.nearby_amenities(1.30, 103.78)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["distance_semantics"], "straight_line_only_not_commute")
        stops = result["payload"]["bus_stops"]
        self.assertEqual([s["name"] for s in stops], ["Near Stop", "Far Stop"])
        self.assertAlmostEqual(stops[0]["latitude"], 1.3001)
        self.assertAlmostEqual(stops[0]["longitude"], 103.7801)
        self.assertEqual(result["payload"]["mrt_stations"][0]["name"], "Test MRT")
        self.assertEqual(result["payload"]["groceries"][0]["name"], "Test Mart")
        self.assertEqual(result["payload"]["schools"][0]["name"], "Test Primary")

    def test_failure_is_unresolved(self) -> None:
        with mock.patch.object(amenities, "post_json", side_effect=AdapterHTTPError("http_429")):
            result = amenities.nearby_amenities(1.30, 103.78)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "http_429")


class OxylabsTests(unittest.TestCase):
    def test_missing_credentials_is_unresolved(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            result = oxylabs.fetch_public_url("https://example.com")
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "missing_credentials")


class LtaDatamallTests(unittest.TestCase):
    def _cache(self, directory: str) -> Path:
        path = Path(directory) / "bus_stops.json"
        path.write_text(json.dumps({
            "provider": "lta_datamall",
            "source": "https://datamall2.mytransport.sg/ltaodataservice/BusStops",
            "dataset": "BusStops",
            "fetched_at": "2026-08-29T04:00:00+00:00",
            "count": 3,
            "stops": [
                {"code": "18011", "name": "Near Stop", "road": "Test Rd", "latitude": 1.3001, "longitude": 103.7801},
                {"code": "18021", "name": "Mid Stop", "road": "Test Rd", "latitude": 1.3020, "longitude": 103.7820},
                {"code": "99999", "name": "Far Stop", "road": "Other Rd", "latitude": 1.4000, "longitude": 103.9000},
            ],
        }), encoding="utf-8")
        return path

    def test_missing_credentials_everywhere(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True), tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(lta_datamall.refresh_bus_stops(Path(tmp) / "c.json")["reason"], "missing_credentials")
            self.assertEqual(lta_datamall.bus_stops_near(1.3, 103.78, cache_path=Path(tmp) / "c.json")["reason"],
                             "missing_credentials")
            self.assertEqual(lta_datamall.bus_arrivals("18011")["reason"], "missing_credentials")

    def test_refresh_paginates_and_caches(self) -> None:
        pages = [
            {"value": [{"BusStopCode": "18011", "Description": "Near Stop", "RoadName": "Test Rd",
                        "Latitude": 1.3001, "Longitude": 103.7801}] * 500},
            {"value": [{"BusStopCode": "18021", "Description": "Mid Stop", "RoadName": "Test Rd",
                        "Latitude": 1.3020, "Longitude": 103.7820}]},
        ]
        with mock.patch.dict("os.environ", {"LTA_DATAMALL_ACCOUNT_KEY": "key"}), \
                mock.patch.object(lta_datamall, "get_json", side_effect=pages), \
                tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "c.json"
            result = lta_datamall.refresh_bus_stops(cache_path)
            self.assertEqual(result["status"], "verified")
            self.assertEqual(result["payload"]["count"], 501)
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
            self.assertEqual(cache["count"], 501)
            self.assertEqual(cache["stops"][0]["code"], "18011")

    def test_near_uses_cache_sorted_and_labelled(self) -> None:
        with mock.patch.dict("os.environ", {"LTA_DATAMALL_ACCOUNT_KEY": "key"}), \
                tempfile.TemporaryDirectory() as tmp:
            result = lta_datamall.bus_stops_near(1.30, 103.78, radius_m=500, cache_path=self._cache(tmp))
            self.assertEqual(result["status"], "verified")
            names = [stop["name"] for stop in result["payload"]["bus_stops"]]
            self.assertEqual(names, ["Near Stop", "Mid Stop"])
            self.assertAlmostEqual(result["payload"]["bus_stops"][0]["latitude"], 1.3001)
            self.assertAlmostEqual(result["payload"]["bus_stops"][0]["longitude"], 103.7801)
            self.assertEqual(result["distance_semantics"], "straight_line_only_not_commute")
            self.assertEqual(result["dataset_fetched_at"], "2026-08-29T04:00:00+00:00")

    def test_arrivals_parse(self) -> None:
        canned = {"Services": [{"ServiceNo": "196", "NextBus": {"EstimatedArrival": "2026-08-29T12:34:56+08:00"}}]}
        with mock.patch.dict("os.environ", {"LTA_DATAMALL_ACCOUNT_KEY": "key"}), \
                mock.patch.object(lta_datamall, "get_json", return_value=canned):
            result = lta_datamall.bus_arrivals("18011")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["payload"]["services"][0]["service"], "196")

    def test_network_failure_is_unresolved(self) -> None:
        with mock.patch.dict("os.environ", {"LTA_DATAMALL_ACCOUNT_KEY": "key"}), \
                mock.patch.object(lta_datamall, "get_json", side_effect=AdapterHTTPError("http_401")), \
                tempfile.TemporaryDirectory() as tmp:
            result = lta_datamall.refresh_bus_stops(Path(tmp) / "c.json")
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "http_401")


class EnrichPipelineTests(unittest.TestCase):
    def test_verified_route_fills_commute_and_reason(self) -> None:
        candidate = _candidate()
        route = mock.Mock(return_value={
            "status": "verified", "provider": "osrm_demo_server", "source": "test://route",
            "checked_at": "t", "duration_minutes": 25.0, "mode": "driving", "payload": {},
        })
        nearby = mock.Mock(return_value={
            "status": "verified", "provider": "overpass_openstreetmap", "source": "test://overpass",
            "checked_at": "t", "distance_semantics": "straight_line_only_not_commute",
            "payload": {"bus_stops": [], "mrt_stations": [], "groceries": [], "schools": []},
        })
        enrich_candidate(candidate, _verified_geocode("SGInnovate"), 20,
                         geocode=_verified_geocode, route=route, nearby=nearby, sleep=lambda _: None)
        self.assertEqual(candidate["commute"]["status"], "verified")
        self.assertEqual(candidate["commute"]["minutes"], 25.0)
        self.assertIs(candidate["commute"]["within_limit"], False)
        self.assertTrue(any("exceeds the requested 20-minute limit" in w for w in candidate["warnings"]))
        self.assertEqual(candidate["rental_evidence"]["fair_rent_expected"], 3200)
        self.assertEqual(candidate["nearby"]["status"], "verified")

    def test_geocode_failure_keeps_everything_unresolved(self) -> None:
        candidate = _candidate()

        def failing_geocode(query: str) -> dict:
            return {"status": "unresolved", "provider": "test", "reason": "no_match", "checked_at": "t"}

        route = mock.Mock()
        nearby = mock.Mock()
        enrich_candidate(candidate, _verified_geocode("SGInnovate"), 20,
                         geocode=failing_geocode, route=route, nearby=nearby, sleep=lambda _: None)
        self.assertEqual(candidate["commute"]["status"], "unresolved")
        self.assertEqual(candidate["nearby"]["status"], "unresolved")
        self.assertEqual(candidate["availability"]["status"], "not_checked")
        route.assert_not_called()
        nearby.assert_not_called()

    def _nearby_verified(self) -> mock.Mock:
        return mock.Mock(return_value={
            "status": "verified", "provider": "overpass_openstreetmap", "source": "test://overpass",
            "checked_at": "t", "distance_semantics": "straight_line_only_not_commute",
            "payload": {"bus_stops": [{"name": "OSM Stop", "straight_line_distance_m": 200, "osm_id": "node/1"}],
                        "mrt_stations": [], "groceries": [], "schools": []},
        })

    def test_lta_bus_stops_replace_osm_when_key_present(self) -> None:
        candidate = _candidate()
        lta_result = {
            "status": "verified", "provider": "lta_datamall", "source": "test://datamall",
            "checked_at": "t2", "dataset_fetched_at": "t1", "dataset_count": 2,
            "distance_semantics": "straight_line_only_not_commute", "search_radius_m": 500,
            "payload": {"bus_stops": [{"name": "Official Stop", "bus_stop_code": "18011",
                                       "road": "Test Rd", "straight_line_distance_m": 150}]},
        }
        with mock.patch.dict("os.environ", {"LTA_DATAMALL_ACCOUNT_KEY": "key"}), \
                mock.patch.object(lta_datamall, "bus_stops_near", return_value=lta_result):
            enrich_candidate(candidate, None, None, geocode=_verified_geocode,
                             route=mock.Mock(), nearby=self._nearby_verified(), sleep=lambda _: None)
        self.assertEqual(candidate["nearby"]["bus_stops"][0]["name"], "Official Stop")
        self.assertEqual(candidate["nearby"]["bus_stops_provider"], "lta_datamall")
        self.assertEqual(candidate["nearby"]["provider"], "overpass_openstreetmap")

    def test_lta_failure_keeps_osm_bus_stops(self) -> None:
        candidate = _candidate()
        with mock.patch.dict("os.environ", {"LTA_DATAMALL_ACCOUNT_KEY": "key"}), \
                mock.patch.object(lta_datamall, "bus_stops_near",
                                  return_value={"status": "unresolved", "provider": "lta_datamall",
                                                "reason": "http_429", "checked_at": "t"}):
            enrich_candidate(candidate, None, None, geocode=_verified_geocode,
                             route=mock.Mock(), nearby=self._nearby_verified(), sleep=lambda _: None)
        self.assertEqual(candidate["nearby"]["bus_stops"][0]["name"], "OSM Stop")
        self.assertNotIn("bus_stops_provider", candidate["nearby"])

    def test_no_key_means_no_lta_call(self) -> None:
        candidate = _candidate()
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(lta_datamall, "bus_stops_near") as near:
            onemap._token_cache.clear()
            enrich_candidate(candidate, None, None, geocode=_verified_geocode,
                             route=mock.Mock(), nearby=self._nearby_verified(), sleep=lambda _: None)
        near.assert_not_called()

    def test_enrich_result_summary_counts(self) -> None:
        result = {
            "request": {"workplace": "SGInnovate", "maximum_commute_minutes": 20},
            "summary": {"commute_truth": "unverified until a routing adapter succeeds"},
            "candidates": [_candidate(), _candidate()],
        }
        route = mock.Mock(return_value={
            "status": "verified", "provider": "osrm_demo_server", "source": "test://route",
            "checked_at": "t", "duration_minutes": 10.0, "mode": "driving", "payload": {},
        })
        nearby = mock.Mock(return_value={"status": "unresolved", "provider": "overpass_openstreetmap",
                                         "reason": "timeout", "checked_at": "t"})
        run_log = enrich_result(result, enrich_top=2, geocode=_verified_geocode,
                                route=route, nearby=nearby, sleep=lambda _: None)
        self.assertEqual(result["summary"]["enrichment"]["commute_verified"], 2)
        self.assertEqual(result["summary"]["enrichment"]["nearby_verified"], 0)
        self.assertIn("verified by a real routing provider for 2 of 2", result["summary"]["commute_truth"])
        self.assertEqual(len(run_log["candidates"]), 2)


def _snapshot(path: Path, rows: list[tuple]) -> Path:
    database = path / "locations.db"
    connection = sqlite3.connect(database)
    connection.execute(
        "CREATE TABLE project_location_groups ("
        " normalized_project TEXT, project TEXT, source_street TEXT, district TEXT,"
        " status TEXT, resolution_reason TEXT, address_count INTEGER,"
        " centroid_latitude REAL, centroid_longitude REAL, provider TEXT,"
        " checked_at TEXT, query TEXT)"
    )
    connection.executemany(
        "INSERT INTO project_location_groups (normalized_project, source_street, status,"
        " resolution_reason, address_count, centroid_latitude, centroid_longitude,"
        " provider, checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
        rows,
    )
    connection.commit()
    connection.close()
    return database


class LocalLocationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_verified_project_returns_snapshot_centroid_and_vintage(self) -> None:
        database = _snapshot(self.root, [
            ("CHANGI GREEN", "UPPER CHANGI ROAD EAST", "verified", "exact_match", 6,
             1.34458, 103.96354, "OneMap-derived bulk address snapshot (2020-06-10)", "2026-08-29T04:24:06Z"),
        ])
        result = local_locations.lookup_project("changi green", database)
        self.assertEqual(result["status"], "verified")
        self.assertAlmostEqual(result["latitude"], 1.34458)
        self.assertAlmostEqual(result["longitude"], 103.96354)
        self.assertIn("2020-06-10", result["provider"])
        # The time the snapshot resolved it, not the time we read it back.
        self.assertEqual(result["checked_at"], "2026-08-29T04:24:06Z")
        self.assertEqual(result["payload"]["resolution_reason"], "exact_match")

    def test_multi_street_project_uses_the_group_with_most_blocks(self) -> None:
        database = _snapshot(self.root, [
            ("SPLIT ESTATE", "STREET A", "verified", "match", 2, 1.30, 103.80, "onemap", "t"),
            ("SPLIT ESTATE", "STREET B", "verified", "match", 9, 1.31, 103.81, "onemap", "t"),
        ])
        result = local_locations.lookup_project("SPLIT ESTATE", database)
        self.assertAlmostEqual(result["latitude"], 1.31)
        self.assertEqual(result["payload"]["source_street"], "STREET B")

    def test_unresolved_project_keeps_the_snapshot_reason(self) -> None:
        database = _snapshot(self.root, [
            ("RESIDENTIAL APARTMENTS", None, "unresolved", "generic_project_name", 0,
             None, None, "onemap_bulk", "t"),
        ])
        result = local_locations.lookup_project("RESIDENTIAL APARTMENTS", database)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "generic_project_name")
        self.assertNotIn("latitude", result)

    def test_absent_project_and_absent_snapshot_are_distinguished(self) -> None:
        database = _snapshot(self.root, [
            ("SOMETHING ELSE", "STREET", "verified", "match", 1, 1.30, 103.80, "onemap", "t"),
        ])
        self.assertEqual(local_locations.lookup_project("NOT HERE", database)["reason"], "not_in_snapshot")
        missing = local_locations.lookup_project("NOT HERE", self.root / "no-such.db")
        self.assertEqual(missing["reason"], "snapshot_unavailable")
        self.assertEqual(local_locations.lookup_project("", database)["reason"], "empty_project")

    def test_snapshot_is_opened_read_only(self) -> None:
        database = _snapshot(self.root, [
            ("A PROJECT", "STREET", "verified", "match", 1, 1.30, 103.80, "onemap", "t"),
        ])
        before = database.read_bytes()
        local_locations.lookup_project("A PROJECT", database)
        self.assertEqual(database.read_bytes(), before)


def _stub_nearby() -> mock.Mock:
    return mock.Mock(return_value={
        "status": "verified", "provider": "overpass_openstreetmap", "source": "test://overpass",
        "checked_at": "t", "distance_semantics": "straight_line_only_not_commute",
        "payload": {"bus_stops": [], "mrt_stations": [], "groceries": [], "schools": []},
    })


class SnapshotFirstEnrichTests(unittest.TestCase):
    def test_snapshot_hit_skips_the_network_geocoder(self) -> None:
        candidate = _candidate()
        candidate["normalized_building"] = "TEST TOWERS"
        geocode = mock.Mock()
        locate = mock.Mock(return_value={
            "status": "verified", "provider": "onemap_project_snapshot", "source": "snapshot",
            "checked_at": "t", "latitude": 1.30, "longitude": 103.80, "payload": {},
        })
        enrich_candidate(candidate, None, 20, geocode=geocode, route=mock.Mock(),
                         nearby=_stub_nearby(), sleep=lambda _: None, locate=locate)
        locate.assert_called_once_with("TEST TOWERS")
        geocode.assert_not_called()
        self.assertEqual(candidate["location"]["status"], "verified")
        self.assertEqual(candidate["location"]["provider"], "onemap_project_snapshot")

    def test_snapshot_miss_falls_back_to_the_network_geocoder(self) -> None:
        candidate = _candidate()
        candidate["normalized_building"] = "TEST TOWERS"
        locate = mock.Mock(return_value={
            "status": "unresolved", "provider": "onemap_project_snapshot",
            "reason": "not_in_snapshot", "checked_at": "t",
        })
        geocode = mock.Mock(return_value={
            "status": "verified", "provider": "nominatim_openstreetmap", "source": "test://geo",
            "checked_at": "t", "latitude": 1.31, "longitude": 103.81, "payload": {},
        })
        enrich_candidate(candidate, None, 20, geocode=geocode, route=mock.Mock(),
                         nearby=_stub_nearby(), sleep=lambda _: None, locate=locate)
        geocode.assert_called_once()
        self.assertEqual(candidate["location"]["provider"], "nominatim_openstreetmap")


if __name__ == "__main__":
    unittest.main()
