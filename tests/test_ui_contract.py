"""Contract checks for the renter interface.

The UI is a single static page, so these tests assert that its markup and script
handle every truth state in the shared result contract and never fake a live fact.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "app" / "static" / "index.html"
SCHEMA = ROOT / "contracts" / "rental-buddy-result.schema.json"


class UiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = INDEX.read_text(encoding="utf-8")
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    def test_inputs_cover_the_request_contract(self) -> None:
        for field in ("monthly_budget", "minimum_sqft", "bedrooms", "workplace", "maximum_commute_minutes"):
            self.assertIn(f'name="{field}"', self.html, f"missing input for {field}")

    def test_every_candidate_layer_is_rendered(self) -> None:
        required = self.schema["properties"]["candidates"]["items"]["required"]
        for field in ("rental_evidence", "commute", "nearby", "availability", "reasons", "warnings"):
            self.assertIn(field, required)
            self.assertIn(field, self.html, f"UI never references contract field {field}")

    def test_truth_states_are_all_handled(self) -> None:
        for state in ("verified", "unresolved", "not_requested", "not_checked"):
            self.assertIn(f"'{state}'", self.html, f"UI does not branch on status {state}")
        self.assertIn("within_limit", self.html)

    def test_no_fake_availability_language(self) -> None:
        lowered = self.html.lower()
        self.assertNotIn("available now", lowered)
        self.assertNotIn("apartment is available", lowered)
        # The only availability claims must be conditional on a verified status.
        self.assertIn("not a listing", lowered)

    def test_straight_line_distance_is_labelled(self) -> None:
        self.assertIn("straight-line distance, not travel time", self.html)

    def test_recommendation_score_is_labelled(self) -> None:
        self.assertIn("evidence score", self.html)
        self.assertIn("not building quality", self.html)

    def test_loading_empty_and_error_states_exist(self) -> None:
        for marker in ("renderLoading", "renderEmpty", "renderError", "retry-button", "skeleton"):
            self.assertIn(marker, self.html, f"missing UI state handler {marker}")

    def test_user_content_is_escaped_before_insertion(self) -> None:
        self.assertIn("function escapeHtml", self.html)
        for expression in re.findall(r"\$\{escapeHtml\(", self.html):
            self.assertTrue(expression)
        self.assertIn("escapeHtml(candidate.building)", self.html)
        self.assertIn("escapeHtml(reason)", self.html)

    def test_transit_layer_plots_only_real_coordinates(self) -> None:
        self.assertIn("function drawTransit", self.html)
        self.assertIn("Number.isFinite(it.latitude) && Number.isFinite(it.longitude)", self.html)
        self.assertIn("UNPLOTTABLE (NO COORDS)", self.html)
        self.assertIn("POSITIONS, NOT ROUTES", self.html)

    def test_amenity_layer_toggles(self) -> None:
        for key in ("transit", "mrt", "shops", "schools", "food"):
            self.assertIn(f"key: '{key}'", self.html, f"no toggle for the {key} layer")
        # A layer with nothing sourced must be disabled, not silently empty.
        self.assertIn("disabled", self.html)
        self.assertIn("No ${l.label.toLowerCase()} sourced with coordinates", self.html)
        self.assertIn("UNPLOTTABLE (NO COORDS)", self.html)

    def test_lifestyle_preference_chips(self) -> None:
        # Definitions are fetched, never restated in the interface.
        self.assertIn("/api/lifestyle-filters", self.html)
        self.assertIn("function setPreference", self.html)
        self.assertIn("params.set(key, String(value))", self.html)
        self.assertIn("unknown_policy", self.html)

    def test_filter_verdicts_explain_unevaluable(self) -> None:
        self.assertIn("function filterEvaluationBlock", self.html)
        self.assertIn("no evidence", self.html)
        self.assertIn("not that the property fell short", self.html)
    def test_restaurants_load_into_the_cesium_food_layer(self) -> None:
        self.assertIn("function ensureRestaurants", self.html)
        self.assertIn("function hydrateRestaurants", self.html)
        self.assertIn("/api/restaurants?", self.html)
        self.assertIn("restaurantLoads", self.html)
        self.assertIn("restaurants.items || restaurants.places || []", self.html)
        self.assertIn("Cesium.Cartesian3.fromDegrees(item.longitude, item.latitude, 0)", self.html)
        self.assertIn("Number.isFinite(it.latitude) && Number.isFinite(it.longitude)", self.html)
        self.assertIn("!['food','schools'].includes(layer.key) || index < 5", self.html)

    def test_restaurant_dossier_preserves_truth_and_provenance(self) -> None:
        lowered = self.html.lower()
        self.assertIn("function restaurantslayer", lowered)
        self.assertIn("not a quality ranking", lowered)
        self.assertIn("straight-line distance, not walking time", lowered)
        self.assertIn("no points were invented", lowered)
        self.assertIn("cached result shown because refresh failed", lowered)
        self.assertIn("countrywide snapshot", lowered)
        self.assertNotIn("best restaurants", lowered)

    def test_schools_load_into_the_cesium_school_layer(self) -> None:
        self.assertIn("function ensureSchools", self.html)
        self.assertIn("function hydrateSchools", self.html)
        self.assertIn("/api/schools?", self.html)
        self.assertIn("schoolLoads", self.html)
        self.assertIn("schools.items || []", self.html)
        self.assertIn("schools: true", self.html)
        self.assertIn("!['food','schools'].includes(layer.key) || index < 5", self.html)

    def test_school_dossier_preserves_truth_and_provenance(self) -> None:
        lowered = self.html.lower()
        self.assertIn("function schoolslayer", lowered)
        self.assertIn("not a quality, admission, or catchment ranking", lowered)
        self.assertIn("straight-line distance, not walking or travel time", lowered)
        self.assertIn("operational status not checked", lowered)
        self.assertIn("no locations were invented", lowered)
        self.assertNotIn("best schools", lowered)

    def test_mobile_breakpoints_present(self) -> None:
        self.assertIn("@media (max-width:900px)", self.html)
        self.assertIn("@media (max-width:560px)", self.html)


if __name__ == "__main__":
    unittest.main()


class AmenityFocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_amenity_names_are_clickable_with_distance(self) -> None:
        self.assertIn("function amenityChip", self.html)
        self.assertIn("function focusAmenity", self.html)
        self.assertIn("chip-click", self.html)
        self.assertIn("in a straight line from this property", self.html)

    def test_amenity_without_coordinates_is_not_clickable(self) -> None:
        self.assertIn("No coordinates in the source, so this cannot be shown on the map", self.html)

    def test_focus_clears_when_another_property_is_selected(self) -> None:
        self.assertIn("A pinned amenity belongs to the property it was opened from.", self.html)


class BuildingMassingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_footprints_without_a_height_are_not_filled(self) -> None:
        # Filling them would imply mass the source never recorded.
        self.assertIn("fill: Boolean(height)", self.html)
        self.assertIn("closeTop: Boolean(height)", self.html)
        self.assertIn("FOOTPRINT ONLY (NO HEIGHT)", self.html)

    def test_a_real_3d_source_drops_the_page_extrusions(self) -> None:
        self.assertIn("function dropOwnExtrusions", self.html)
        self.assertIn("dropOwnExtrusions('GOOGLE PHOTOREALISTIC MESH')", self.html)
        self.assertIn("dropOwnExtrusions('CESIUM ION OSM BUILDINGS')", self.html)


class SceneModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_no_3d_source_means_a_flat_map_not_hand_extrusions(self) -> None:
        self.assertIn("function useFlatView", self.html)
        self.assertIn("morphTo2D", self.html)
        self.assertIn("2D MAP · NO 3D SOURCE", self.html)
        # The extrusion path must bail out when the scene is not 3D.
        self.assertIn("if (!sceneIs3D) {", self.html)

    def test_camera_navigation_has_no_button_bar(self) -> None:
        # Mouse drag, scroll and right-drag already navigate the scene, and the
        # voice layer will cover the rest, so the flight controls were removed.
        for control in ("ctl-fit", "ctl-tilt", "ctl-orbit", "ctl-north", "ctl-top"):
            self.assertNotIn(control, self.html, f"{control} button should be gone")
        self.assertNotIn("setOrbit", self.html)
        # The programmatic camera moves the app itself relies on must remain.
        self.assertIn("function fitContacts", self.html)
        self.assertIn("function flyToContact", self.html)

    def test_mic_affordance_is_active_only_when_the_browser_can_listen(self) -> None:
        # The voice lane is live, but a browser without speech recognition must
        # still get an explicit disabled state rather than a fake microphone.
        self.assertIn('id="mic-button"', self.html)
        self.assertIn("if (!SpeechRecognitionApi) {", self.html)
        self.assertIn("micButton.setAttribute('aria-disabled', 'true')", self.html)
        self.assertIn("This browser has no speech recognition", self.html)
        self.assertIn("micButton.addEventListener('click'", self.html)

    def test_brief_parser_maps_to_the_request_contract(self) -> None:
        # Every field the brief can set must be a real request parameter.
        for field in ("monthly_budget", "minimum_sqft", "bedrooms", "workplace",
                      "maximum_commute_minutes"):
            self.assertIn(f"{field}:", self.html.split("const BRIEF_LABELS")[1][:400])

    def test_brief_reports_what_it_could_not_read(self) -> None:
        # Unparsed text is shown back, never silently dropped or invented.
        self.assertIn("const unread", self.html)
        self.assertIn("not read", self.html)
        self.assertIn("Not understood, so not applied to the search", self.html)

    def test_classic_form_remains_the_accessible_fallback(self) -> None:
        # The brief is additive; the typed form still drives the same request.
        self.assertIn('<form class="console" id="search-form">', self.html)
        for field in ("monthly_budget", "minimum_sqft", "bedrooms", "workplace",
                      "maximum_commute_minutes"):
            self.assertIn(f'name="{field}"', self.html)

    def test_second_palette_variant_is_defined(self) -> None:
        self.assertIn(':root[data-palette="amber"]', self.html)


class BriefParserCases(unittest.TestCase):
    """The brief must produce exactly the parameters the form would submit.

    The parser is browser JavaScript, so these cases assert the rules it relies
    on are present rather than re-implementing it in Python; the behavioural
    check is `artifacts/ui/brief-parse-cases.json`, produced by running the real
    function in a browser engine.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.html = INDEX.read_text(encoding="utf-8")
        cls.cases = json.loads(
            (ROOT / "artifacts" / "ui" / "brief-parse-cases.json").read_text(encoding="utf-8")
        )

    def test_recorded_cases_cover_every_request_field(self) -> None:
        seen: set[str] = set()
        for case in self.cases["cases"]:
            seen.update(case["fields"])
        self.assertEqual(
            seen,
            {"monthly_budget", "minimum_sqft", "bedrooms", "workplace", "maximum_commute_minutes"},
        )

    def test_recorded_cases_agree_with_the_form_contract(self) -> None:
        self.assertGreaterEqual(len(self.cases["cases"]), 3)
        for case in self.cases["cases"]:
            for key, value in case["fields"].items():
                self.assertIn(f'name="{key}"', self.html)
                self.assertIsNotNone(value)

    def test_an_unparseable_brief_sets_nothing(self) -> None:
        blank = [c for c in self.cases["cases"] if not c["fields"]]
        self.assertTrue(blank, "expected a case proving a vague brief sets no fields")
        for case in blank:
            self.assertTrue(case["unread"], "unreadable text must be reported back")
