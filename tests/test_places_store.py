"""Offline amenity snapshot lookups.

These run against the packaged datasets, which is the point: they prove the map
layers work with no network, the way the Daytona sandbox has to run them.
"""

from __future__ import annotations

import unittest
from unittest import mock

from rental_buddy import places_store

# One-north, chosen because every layer has something nearby.
LAT, LON = 1.2996, 103.7876


class LayerTests(unittest.TestCase):
    def test_every_layer_resolves_from_packaged_data(self) -> None:
        nearby = places_store.amenities_near(LAT, LON)
        self.assertEqual(nearby["status"], "verified")
        for layer in ("bus_stops", "mrt_stations", "groceries", "schools"):
            source = nearby["layer_sources"][layer]
            self.assertEqual(source["status"], "verified", f"{layer} did not resolve")
            self.assertTrue(source["provider"], f"{layer} has no provider recorded")

    def test_results_are_sorted_and_within_the_radius(self) -> None:
        nearby = places_store.amenities_near(LAT, LON, radius_m=600, limit=5)
        for layer in ("bus_stops", "mrt_stations", "groceries", "schools"):
            items = nearby[layer]
            distances = [item["straight_line_distance_m"] for item in items]
            self.assertEqual(distances, sorted(distances), f"{layer} not sorted")
            self.assertTrue(all(d <= 600 for d in distances), f"{layer} exceeded the radius")
            self.assertLessEqual(len(items), 5)

    def test_every_item_carries_coordinates_so_it_can_be_plotted(self) -> None:
        nearby = places_store.amenities_near(LAT, LON)
        for layer in ("bus_stops", "mrt_stations", "groceries", "schools"):
            for item in nearby[layer]:
                self.assertIsInstance(item["latitude"], float)
                self.assertIsInstance(item["longitude"], float)

    def test_bus_stops_keep_official_codes_and_lta_provenance(self) -> None:
        nearby = places_store.amenities_near(LAT, LON)
        self.assertEqual(nearby["bus_stops_provider"], "lta_datamall")
        self.assertTrue(all(stop.get("bus_stop_code") for stop in nearby["bus_stops"]))

    def test_distances_are_labelled_straight_line(self) -> None:
        self.assertEqual(
            places_store.amenities_near(LAT, LON)["distance_semantics"],
            "straight_line_only_not_commute",
        )

    def test_open_sea_returns_empty_layers_not_errors(self) -> None:
        nearby = places_store.amenities_near(1.0, 105.0, radius_m=500)
        self.assertEqual(nearby["status"], "verified")
        self.assertEqual(nearby["bus_stops"], [])
        self.assertEqual(nearby["schools"], [])


class MissingDatasetTests(unittest.TestCase):
    def test_missing_snapshot_is_unresolved_for_that_layer_only(self) -> None:
        places_store._table_rows.cache_clear()
        with mock.patch.object(places_store, "SCHOOLS_DB", places_store.PROJECT_ROOT / "nope.db"):
            nearby = places_store.amenities_near(LAT, LON)
        places_store._table_rows.cache_clear()
        self.assertEqual(nearby["layer_sources"]["schools"]["status"], "unresolved")
        self.assertEqual(nearby["schools"], [])
        self.assertIn("schools", nearby["partial_layers_unresolved"])
        # The other layers are unaffected.
        self.assertEqual(nearby["layer_sources"]["bus_stops"]["status"], "verified")


class ProjectLookupTests(unittest.TestCase):
    def test_known_project_resolves_and_reports_layers(self) -> None:
        result = places_store.amenities_for_project("RIVERSAILS")
        self.assertEqual(result["location"]["status"], "verified")
        self.assertEqual(result["nearby"]["status"], "verified")
        self.assertTrue(result["nearby"]["bus_stops"])

    def test_unknown_project_is_unresolved_not_empty(self) -> None:
        result = places_store.amenities_for_project("NO SUCH BUILDING XYZ")
        self.assertEqual(result["nearby"]["status"], "unresolved")
        self.assertEqual(result["nearby"]["reason"], "project_location_unresolved")

    def test_blank_project_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            places_store.amenities_for_project("  ")


if __name__ == "__main__":
    unittest.main()


class ServerAmenityAttachmentTests(unittest.TestCase):
    """The recommendations endpoint must attach evidence before judging filters."""

    def test_amenities_are_attached_only_where_missing(self) -> None:
        from rental_buddy.server import _attach_offline_amenities

        live = {"status": "verified", "provider": "overpass_openstreetmap", "groceries": []}
        result = {"candidates": [
            {"building": "RIVERSAILS", "normalized_building": "RIVERSAILS", "nearby": {"status": "not_enriched"}},
            {"building": "ALREADY LIVE", "nearby": live},
        ]}
        _attach_offline_amenities(result)
        self.assertEqual(result["candidates"][0]["nearby"]["provider"], "packaged_snapshots")
        self.assertTrue(result["candidates"][0]["nearby"]["bus_stops"])
        # A live enrichment result is never replaced by a snapshot.
        self.assertIs(result["candidates"][1]["nearby"], live)

    def test_unresolvable_project_stays_unresolved(self) -> None:
        from rental_buddy.server import _attach_offline_amenities

        result = {"candidates": [{"building": "NO SUCH BUILDING XYZ", "nearby": {"status": "not_enriched"}}]}
        _attach_offline_amenities(result)
        self.assertEqual(result["candidates"][0]["nearby"]["status"], "unresolved")


class EnvFileTests(unittest.TestCase):
    """A key sitting in .env has to reach the process, or the browser is told
    no key is configured and the scene silently drops to the 2D fallback."""

    def test_env_file_values_load_without_overwriting_real_env(self) -> None:
        import os
        import tempfile
        from pathlib import Path as P

        from rental_buddy.config import load_env_file

        with tempfile.TemporaryDirectory() as tmp:
            path = P(tmp) / ".env"
            path.write_text(
                "# comment\n\nGOOGLE_MAPS_API_KEY=from-file\n"
                'QUOTED_KEY="quoted-value"\nALREADY_SET=from-file\nMALFORMED\n',
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"ALREADY_SET": "from-environment"}, clear=False):
                loaded = load_env_file(path)
                self.assertIn("GOOGLE_MAPS_API_KEY", loaded)
                self.assertEqual(os.environ["GOOGLE_MAPS_API_KEY"], "from-file")
                self.assertEqual(os.environ["QUOTED_KEY"], "quoted-value")
                # An explicitly exported value always wins.
                self.assertEqual(os.environ["ALREADY_SET"], "from-environment")
                del os.environ["GOOGLE_MAPS_API_KEY"], os.environ["QUOTED_KEY"]

    def test_missing_env_file_is_not_an_error(self) -> None:
        from pathlib import Path as P

        from rental_buddy.config import load_env_file

        self.assertEqual(load_env_file(P("/nonexistent/.env")), [])
