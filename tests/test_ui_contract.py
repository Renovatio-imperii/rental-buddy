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

    def test_every_mapped_restaurant_is_a_keyboard_accessible_map_control(self) -> None:
        self.assertIn('class="restaurant-row chip-click"', self.html)
        self.assertIn('data-amenity="food"', self.html)
        self.assertIn('type="button"', self.html)
        self.assertIn("items.slice(10).map(restaurantRow)", self.html)
        self.assertIn("Show ${items.length - 10} more mapped restaurants", self.html)

    def test_unmapped_restaurant_is_not_presented_as_clickable(self) -> None:
        self.assertIn('class="restaurant-row nofix"', self.html)
        self.assertIn("No coordinates in the source, so this restaurant cannot be shown on the map", self.html)

    def test_verified_workplace_is_a_fly_to_control(self) -> None:
        self.assertIn("function workplaceLayer", self.html)
        self.assertIn('data-amenity="workplace"', self.html)
        self.assertIn("VIEW ON MAP", self.html)
        self.assertIn("Position recovered from the verified routing request", self.html)

    def test_building_header_uses_address_instead_of_position_card(self) -> None:
        rendered = self.html.split('dossierEl.innerHTML = `<div class="dossier">', 1)[1]
        rendered = rendered.split("</div>`;", 1)[0]
        self.assertIn("dossier-address", rendered)
        self.assertNotIn("locationLayer(candidate)", rendered)

    def test_demo_commutes_are_real_and_honestly_labelled(self) -> None:
        self.assertIn("function hydrateCommutes", self.html)
        self.assertIn("/api/commutes?", self.html)
        self.assertIn("mode:route.mode || 'public_transport'", self.html)
        self.assertIn("provider:route.provider", self.html)
        self.assertIn("workplace_location:data.workplace", self.html)

    def test_failed_commute_is_neutral_not_red(self) -> None:
        unresolved_branch = self.html.split("if (cm.status === 'unresolved')", 1)[1].split("if (cm.status === 'not_requested')", 1)[0]
        self.assertIn("layer('pending', 'not available'", unresolved_branch)
        self.assertNotIn("layer('unresolved'", unresolved_branch)

    def test_internal_layout_warning_is_not_customer_facing(self) -> None:
        self.assertIn("warning !== 'POSSIBLE_LAYOUT_JUMP'", self.html)
        self.assertIn("visibleWarnings.length", self.html)

    def test_dossier_has_a_clear_information_hierarchy(self) -> None:
        for heading in ("Rental evidence", "Map and commute", "What is nearby", "Why it fits"):
            self.assertIn(heading, self.html)
        rendered = self.html.split('dossierEl.innerHTML = `<div class="dossier">', 1)[1]
        self.assertLess(rendered.index("Why it fits"), rendered.index("Rental evidence"))

    def test_nearby_amenities_have_distinct_visual_categories(self) -> None:
        self.assertIn("function amenityGroup", self.html)
        for css_class, heading in (
            ("amenity-bus", "Bus stops"),
            ("amenity-mrt", "MRT stations"),
            ("amenity-grocery", "Groceries"),
            ("amenity-school", "Schools"),
        ):
            self.assertIn(css_class, self.html)
            self.assertIn(heading, self.html)
        self.assertIn("No sourced ${escapeHtml(label.toLowerCase())} locations", self.html)

    def test_dossier_hides_unrequested_availability_block(self) -> None:
        rendered = self.html.split('dossierEl.innerHTML = `<div class="dossier">', 1)[1]
        self.assertNotIn("availabilityLayer(candidate)", rendered.split("</div>`;", 1)[0])

    def test_long_provenance_is_collapsed_but_preserved(self) -> None:
        self.assertIn('class="source-details"', self.html)
        self.assertIn("<summary>Source details</summary>", self.html)

    def test_commute_never_estimates_time_from_distance(self) -> None:
        self.assertIn("A real public-transport route", self.html)
        self.assertIn("No travel time is estimated from distance alone", self.html)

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
        self.assertIn("!sourceAddress.includes(postcode)", self.html)
        self.assertNotIn("best schools", lowered)

    def test_school_dossier_is_compact_and_not_duplicated(self) -> None:
        self.assertNotIn("amenityGroup('school', 'Schools'", self.html)
        self.assertIn("items.slice(0, 5).map(schoolRow)", self.html)
        self.assertIn("Show ${items.length - 5} more schools", self.html)
        self.assertIn('class="school-row chip-click"', self.html)

    def test_fitness_dossier_loads_below_restaurants_with_fly_to(self) -> None:
        self.assertIn("function fitnessLayer", self.html)
        self.assertIn("function ensureFitness", self.html)
        self.assertIn("/api/fitness?", self.html)
        self.assertIn("restaurantsLayer(candidate) + fitnessLayer(candidate)", self.html)
        self.assertIn('class="fitness-row chip-click"', self.html)
        self.assertIn('data-amenity="fitness"', self.html)
        self.assertIn("{ key: 'fitness', label: 'Gyms'", self.html)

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

    def test_session_opens_tilted_onto_marina_bay_sands(self) -> None:
        # The first frame is a 3D look at a landmark, not a top-down square of
        # island.
        self.assertIn("const MARINA_BAY_SANDS = { lon: 103.8607, lat: 1.2834 };", self.html)
        self.assertIn("function frameOpeningView", self.html)
        self.assertIn("frameOpeningView({ flat: false });", self.html)
        # A scene with no 3D source has nothing to tilt onto, so it looks down.
        self.assertIn("OPENING_FLAT_ALTITUDE", self.html)
        # The old top-down opening over the island centre is gone, and with it
        # the second, different default view the empty fit used to fly to.
        self.assertNotIn("const SINGAPORE = {", self.html)
        self.assertNotIn("SINGAPORE.lon", self.html)

    def test_no_shortlist_is_screened_until_the_operator_asks(self) -> None:
        # The page used to run a search on load, putting four buildings and a
        # camera flight in front of a question nobody had asked.
        self.assertNotIn("else search();\n});", self.html)
        # An untouched session says so, in both rails and over the scene.
        self.assertIn("state.searched", self.html)
        self.assertIn("rail-idle", self.html)
        self.assertIn("Marina Bay · standing by", self.html)
        # A link that carries search fields is still a search someone asked for.
        self.assertIn("else if (shared) search();", self.html)
        # Picking a shortlist row is what flies the camera in.
        self.assertIn("function flyToContact", self.html)

    def test_selecting_a_condo_closes_to_two_hundred_metres(self) -> None:
        # Selecting a building frames the building, not the district around it.
        self.assertIn("const CONTACT_RANGE = 200;", self.html)
        self.assertIn(
            "new Cesium.HeadingPitchRange(camera().heading, Cesium.Math.toRadians(-34), CONTACT_RANGE)",
            self.html)

    def test_camera_navigation_has_no_button_bar(self) -> None:
        # Mouse drag, scroll and right-drag already navigate the scene, and the
        # voice layer will cover the rest, so the flight controls were removed.
        for control in ("ctl-fit", "ctl-tilt", "ctl-orbit", "ctl-north", "ctl-top"):
            self.assertNotIn(control, self.html, f"{control} button should be gone")
        self.assertNotIn("setOrbit", self.html)
        # The programmatic camera moves the app itself relies on must remain.
        self.assertIn("function fitContacts", self.html)
        self.assertIn("function flyToContact", self.html)

    def test_voice_is_the_primary_input_and_really_listens(self) -> None:
        # The brief is spoken now, so the mic must be wired to a real engine
        # rather than labelled as a placeholder.
        self.assertIn('id="mic-button"', self.html)
        self.assertIn("window.SpeechRecognition || window.webkitSpeechRecognition", self.html)
        self.assertIn("recognition.start()", self.html)
        self.assertIn("recognition.onresult", self.html)
        # The typed brief box it replaced is gone.
        self.assertNotIn('id="brief-input"', self.html)
        self.assertNotIn('id="brief-read"', self.html)

    def test_mic_is_not_drawn_as_working_where_speech_is_missing(self) -> None:
        # A control that looks like working voice but cannot listen is a
        # forbidden output, so the unsupported branch must disable and say so.
        self.assertIn("if (!SpeechRecognitionApi) {", self.html)
        self.assertIn("Voice unavailable here", self.html)
        self.assertIn("This browser has no speech recognition", self.html)
        self.assertIn("aria-disabled", self.html)

    def test_speech_failures_are_named_not_swallowed(self) -> None:
        # Every failure the API can report is explained in its own terms, and a
        # refused microphone is never reported as an empty search.
        self.assertIn("const SPEECH_ERRORS", self.html)
        for error in ("not-allowed", "audio-capture", "network", "no-speech"):
            self.assertIn(f"'{error}'", self.html)
        self.assertIn("recognition.onerror", self.html)
        self.assertIn("Nothing was heard, so no field was changed.", self.html)

    def test_transcript_is_shown_verbatim_beside_the_chips(self) -> None:
        # A misheard word must be visible, not silently searched for.
        self.assertIn('id="brief-heard"', self.html)
        self.assertIn("Heard by your browser", self.html)
        self.assertIn('aria-live="polite"', self.html)

    def test_the_bottom_bar_is_one_row(self) -> None:
        # The scene keeps the height: the preference row and the standing brief
        # panel are gone, and what replaced them starts closed.
        self.assertNotIn('<div class="prefs"', self.html)
        self.assertIn('<div class="brief" id="brief" hidden>', self.html)
        # The microphone and the district field live in the search bar itself.
        form = self.html.split('<form class="console" id="search-form">')[1].split("</form>")[0]
        self.assertIn('id="mic-button"', form)
        self.assertIn('name="district"', form)

    def test_the_console_carries_only_the_visible_search_criteria(self) -> None:
        # Criteria are set by voice or by the console fields themselves. The
        # must-have preference popover and the enrichment file loader were
        # removed, so neither their markup nor their handlers may linger.
        for gone in ('id="pref-toggle"', 'id="pref-pop"', 'id="pref-count"',
                     'id="pref-add"', 'id="pref-policy"', 'id="loadfile-btn"',
                     'id="artifact-input"'):
            self.assertNotIn(gone, self.html, f"{gone} was removed from the console")
        for gone in ("prefState", "filterDefinitions", "loadFilterDefinitions",
                     "artifactInput", "/api/lifestyle-filters"):
            self.assertNotIn(gone, self.html, f"{gone} is dead script after the removal")

    def test_district_is_searchable_and_bounded(self) -> None:
        # District reaches the endpoint as a form field, and the spoken form is
        # parsed into the comma list that endpoint accepts.
        self.assertIn('name="district"', self.html)
        self.assertIn("fields.district = kept.join(',')", self.html)
        self.assertIn("n >= 1 && n <= 28", self.html)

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
            {"monthly_budget", "minimum_sqft", "bedrooms", "workplace",
             "maximum_commute_minutes", "district"},
        )

    def test_recorded_cases_agree_with_the_form_contract(self) -> None:
        self.assertGreaterEqual(len(self.cases["cases"]), 3)
        for case in self.cases["cases"]:
            for key, value in case["fields"].items():
                self.assertIn(f'name="{key}"', self.html)
                self.assertIsNotNone(value)

    def test_spoken_briefs_without_punctuation_are_recorded(self) -> None:
        # Speech returns no commas, so the unpunctuated form is the normal one
        # and must be covered by a recorded case rather than assumed.
        spoken = [c for c in self.cases["cases"] if "," not in c["brief"]]
        self.assertTrue(spoken, "expected a recorded case for an unpunctuated spoken brief")
        self.assertTrue(
            any(len(c["fields"]) >= 3 for c in spoken),
            "an unpunctuated brief must still fill several fields",
        )

    def test_a_workplace_never_swallows_the_words_after_it(self) -> None:
        # Without a comma to stop it, "near X 20 minutes" used to record the
        # commute inside the workplace name and search for a place that was
        # never said.
        for case in self.cases["cases"]:
            place = case["fields"].get("workplace")
            if place is None:
                continue
            self.assertNotRegex(
                place,
                r"(?i)\b\d[\d,.]*\s*(?:min(?:ute)?s?|sq\s?ft|sqft|sf|bed(?:room)?s?|br|dollars?)\b",
                f"workplace {place!r} swallowed a measured quantity",
            )
            for joiner in (" with ", " and ", " within "):
                self.assertNotIn(joiner, f" {place} ", f"workplace {place!r} ran into a new clause")

    def test_a_spoken_district_reaches_the_filter(self) -> None:
        spoken = {c["brief"]: c for c in self.cases["cases"]}
        listed = [c for c in self.cases["cases"] if c["fields"].get("district")]
        self.assertTrue(listed, "expected a recorded case setting a district")
        multi = [c for c in listed if "," in c["fields"]["district"]]
        self.assertTrue(multi, "expected a recorded case listing several districts")
        for case in listed:
            for number in case["fields"]["district"].split(","):
                self.assertTrue(1 <= int(number) <= 28)

    def test_an_impossible_district_is_dropped_not_sent(self) -> None:
        # A misheard number must not become a filter that can match nothing.
        bad = [c for c in self.cases["cases"] if "district 99" in c["brief"]]
        self.assertTrue(bad, "expected a recorded out-of-range district case")
        for case in bad:
            self.assertIsNone(case["fields"].get("district"))
            self.assertIn("99", case["unread"])

    def test_place_names_holding_a_number_word_survive(self) -> None:
        # The spoken-number pass must not rewrite "one-north" or "Block 71".
        places = {c["fields"].get("workplace") for c in self.cases["cases"]}
        self.assertIn("one-north", places)
        self.assertIn("Block 71", places)

    def test_spoken_number_words_only_convert_before_a_unit(self) -> None:
        self.assertIn("const NUMBER_WORDS", self.html)
        self.assertIn("function spokenNumbers", self.html)
        self.assertIn("NUMBER_UNIT", self.html)
        # A conversion is anchored to a following unit, never applied bare.
        self.assertIn(r"(?=\\s+${NUMBER_UNIT})", self.html)

    def test_an_unparseable_brief_sets_nothing(self) -> None:
        blank = [c for c in self.cases["cases"] if not c["fields"]]
        self.assertTrue(blank, "expected a case proving a vague brief sets no fields")
        for case in blank:
            self.assertTrue(case["unread"], "unreadable text must be reported back")
