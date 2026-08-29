"""Offline tests for the Nosana speech adapter and the spoken-brief interpreter.

Every HTTP boundary is mocked. These tests never call Nosana, so they never
spend credits, and they must keep passing on a laptop with no endpoint
configured at all.
"""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
import urllib.error
from unittest import mock

from rental_buddy import voice
from rental_buddy.adapters import nosana_voice

ENDPOINT_ENV = {"NOSANA_STT_ENDPOINT": "https://node.example.nos.ci"}
AUDIO = b"\x1aE\xdf\xa3" + b"\x00" * 4096  # Plausible webm-sized payload.


class _Response(io.BytesIO):
    """Minimal stand-in for the object urlopen yields inside a with-block."""

    status = 200

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _json_response(payload: dict, status: int = 200) -> _Response:
    response = _Response(json.dumps(payload).encode("utf-8"))
    response.status = status
    return response


class TranscriptionTests(unittest.TestCase):
    def test_no_endpoint_is_unresolved_not_a_guess(self) -> None:
        with mock.patch.dict("os.environ", {"NOSANA_STT_ENDPOINT": ""}, clear=False):
            result = nosana_voice.transcribe(AUDIO)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "missing_endpoint")
        self.assertNotIn("payload", result)

    def test_successful_transcription_keeps_provenance(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen",
                        return_value=_json_response({"text": " two bedrooms near Raffles Place ",
                                                     "language": "en"})):
            result = nosana_voice.transcribe(AUDIO, "audio/webm", request_id="req-1")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["provider"], "nosana")
        self.assertEqual(result["payload"], "two bedrooms near Raffles Place")
        self.assertEqual(result["request_id"], "req-1")
        self.assertIn("checked_at", result)
        self.assertIsInstance(result["latency_ms"], int)

    def test_result_never_carries_the_recording(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen", return_value=_json_response({"text": "hello"})):
            result = nosana_voice.transcribe(AUDIO)
        self.assertNotIn(AUDIO, json.dumps(result, default=str).encode("utf-8"))

    def test_service_answering_with_nothing_stays_unresolved(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen", return_value=_json_response({"text": "   "})):
            result = nosana_voice.transcribe(AUDIO)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "empty_transcript")

    def test_warming_deployment_is_distinguishable_from_failure(self) -> None:
        error = urllib.error.HTTPError("url", 503, "Service Unavailable", {}, None)
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen", side_effect=error):
            result = nosana_voice.transcribe(AUDIO)
        self.assertEqual(result["reason"], "service_warming_up")

    def test_timeout_is_reported_honestly(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            result = nosana_voice.transcribe(AUDIO)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "timeout")

    def test_oversized_and_silent_clips_never_reach_the_gpu(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen") as urlopen:
            too_large = nosana_voice.transcribe(b"0" * (nosana_voice.MAX_AUDIO_BYTES + 1))
            too_short = nosana_voice.transcribe(b"0" * 10)
            wrong_type = nosana_voice.transcribe(AUDIO, "video/mp4")
        self.assertEqual(too_large["reason"], "audio_too_large")
        self.assertEqual(too_short["reason"], "audio_too_short")
        self.assertEqual(wrong_type["reason"], "unsupported_audio_type")
        urlopen.assert_not_called()

    def test_multipart_body_carries_the_audio_and_the_model(self) -> None:
        body, content_type = nosana_voice._multipart(AUDIO, "audio/webm", "utterance.webm")
        self.assertIn("multipart/form-data; boundary=", content_type)
        self.assertIn(AUDIO, body)
        self.assertIn(b'name="model"', body)
        self.assertIn(b'filename="utterance.webm"', body)
        self.assertTrue(body.rstrip().endswith(b"--"))

    def test_management_api_key_is_never_sent_to_the_service(self) -> None:
        captured: dict[str, object] = {}

        def capture(request, timeout=None):  # noqa: ANN001
            captured["headers"] = dict(request.header_items())
            return _json_response({"text": "hello"})

        environment = {**ENDPOINT_ENV, "NOSANA_API_KEY": "secret-management-key"}
        with mock.patch.dict("os.environ", environment, clear=False), \
             mock.patch("urllib.request.urlopen", side_effect=capture):
            nosana_voice.transcribe(AUDIO)
        self.assertNotIn(
            "secret-management-key",
            json.dumps(captured.get("headers", {}), default=str),
        )


class HealthTests(unittest.TestCase):
    def test_unconfigured_health_reports_not_configured(self) -> None:
        with mock.patch.dict("os.environ", {"NOSANA_STT_ENDPOINT": ""}, clear=False):
            result = nosana_voice.health()
        self.assertEqual(result["status"], "unresolved")
        self.assertFalse(result["configured"])

    def test_healthy_deployment_is_verified(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen", return_value=_json_response({"ok": True})):
            result = nosana_voice.health()
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["configured"])

    def test_unreachable_deployment_is_not_reported_healthy(self) -> None:
        with mock.patch.dict("os.environ", ENDPOINT_ENV, clear=False), \
             mock.patch("urllib.request.urlopen",
                        side_effect=urllib.error.URLError("no route")):
            result = nosana_voice.health()
        self.assertEqual(result["status"], "unresolved")
        self.assertTrue(result["configured"])


class SpokenNumberTests(unittest.TestCase):
    def test_number_words_become_digits(self) -> None:
        cases = {
            "thirty-five hundred": "3500",
            "three thousand five hundred": "3500",
            "six hundred": "600",
            "twenty": "20",
            "two": "2",
            "one thousand": "1000",
        }
        for spoken, expected in cases.items():
            with self.subTest(spoken=spoken):
                self.assertEqual(voice._spoken_numbers_to_digits(spoken).strip(), expected)

    def test_building_names_keep_their_words(self) -> None:
        # The rewrite is only applied to the numeric copy; the interpreter reads
        # names from the original transcript.
        command = voice.interpret("go to Marina One Residences")
        self.assertEqual(command["building_query"], "Marina One Residences")


class RentalBriefTests(unittest.TestCase):
    def test_dictated_brief_fills_the_console_parameters(self) -> None:
        command = voice.interpret(
            "My budget is thirty-five hundred dollars, I need at least six hundred "
            "square feet near SGInnovate, under twenty minutes"
        )
        self.assertIn("set_rental_brief", command["intents"])
        self.assertEqual(command["rental_filters"], {
            "monthly_budget": 3500,
            "minimum_sqft": 600,
            "bedrooms": None,
            "workplace": "SGInnovate",
            "maximum_commute_minutes": 20,
        })

    def test_typed_style_brief_matches_the_same_parameters(self) -> None:
        command = voice.interpret("S$3,500, at least 600 sqft, 2 bed near SGInnovate, 20 min")
        filters = command["rental_filters"]
        self.assertEqual(filters["monthly_budget"], 3500)
        self.assertEqual(filters["minimum_sqft"], 600)
        self.assertEqual(filters["bedrooms"], 2)
        self.assertEqual(filters["workplace"], "SGInnovate")
        self.assertEqual(filters["maximum_commute_minutes"], 20)

    def test_a_parameter_not_spoken_is_left_unset(self) -> None:
        command = voice.interpret("two bedrooms please")
        self.assertEqual(command["rental_filters"]["bedrooms"], 2)
        self.assertIsNone(command["rental_filters"]["monthly_budget"])
        self.assertIsNone(command["rental_filters"]["workplace"])

    def test_size_is_not_mistaken_for_budget(self) -> None:
        command = voice.interpret("at least six hundred square feet")
        self.assertEqual(command["rental_filters"]["minimum_sqft"], 600)
        self.assertIsNone(command["rental_filters"]["monthly_budget"])

    def test_silence_produces_no_filters_and_no_intents(self) -> None:
        command = voice.interpret("")
        self.assertEqual(command["intents"], [])
        self.assertTrue(all(value is None for value in command["rental_filters"].values()))


class MapCommandTests(unittest.TestCase):
    def test_building_and_amenities_in_one_utterance(self) -> None:
        command = voice.interpret(
            "Go to Marina One Residences and show groceries and gyms within one kilometre"
        )
        self.assertIn("focus_building", command["intents"])
        self.assertIn("show_nearby", command["intents"])
        self.assertEqual(command["building_query"], "Marina One Residences")
        self.assertEqual(
            [match["normalized_project"] for match in command["building_matches"]],
            ["MARINA ONE RESIDENCES"],
        )
        self.assertEqual(sorted(command["amenity_layers"]), ["fitness", "grocery"])
        self.assertEqual(command["radius_m"], 1000)

    def test_unknown_building_yields_no_match_and_an_ambiguity(self) -> None:
        command = voice.interpret("Take me to Nonexistent Gardens Residences")
        self.assertEqual(command["building_matches"], [])
        self.assertTrue(
            any(item["reason"] == "no_match_in_rental_database" for item in command["ambiguities"])
        )

    def test_several_matches_are_offered_rather_than_chosen(self) -> None:
        command = voice.interpret("show me Keppel Bay")
        self.assertGreater(len(command["building_matches"]), 1)
        self.assertTrue(
            any(item["reason"] == "several_matches" for item in command["ambiguities"])
        )

    def test_amenity_request_alone_is_not_read_as_a_building(self) -> None:
        command = voice.interpret("show me the restaurants nearby")
        self.assertIsNone(command["building_query"])
        self.assertEqual(command["amenity_layers"], ["restaurant"])
        self.assertNotIn("focus_building", command["intents"])

    def test_spoken_connector_reaches_a_symbol_in_the_database(self) -> None:
        # The database stores "THE SAIL @ MARINA BAY"; nobody says "at sign".
        command = voice.interpret("Show me The Sail at Marina Bay and nearby MRT and restaurants")
        self.assertEqual(
            [match["project"] for match in command["building_matches"]],
            ["THE SAIL @ MARINA BAY"],
        )
        self.assertEqual(sorted(command["amenity_layers"]), ["rail", "restaurant"])
        self.assertEqual(command["ambiguities"], [])

    def test_unread_is_readable_after_a_dictated_brief(self) -> None:
        command = voice.interpret(
            "My budget is thirty-five hundred dollars, I need at least six hundred "
            "square feet near SGInnovate, under twenty minutes"
        )
        # Everything in that sentence is accounted for by a rule, so there is
        # nothing to report back; earlier the number rewrite glued words
        # together and left debris like "3500dollars" here.
        self.assertEqual(command["unread"], "")

    def test_cancel_is_recognised(self) -> None:
        self.assertIn("cancel", voice.interpret("cancel that")["intents"])

    def test_every_command_requires_confirmation(self) -> None:
        for utterance in ("go to Marina One Residences", "budget 4000", "show me gyms"):
            with self.subTest(utterance=utterance):
                command = voice.interpret(utterance)
                self.assertTrue(command["needs_confirmation"])
                self.assertEqual(command["schema_version"], "rental-buddy-voice-1.0")

    def test_unknown_amenity_is_not_forced_into_a_known_layer(self) -> None:
        command = voice.interpret("show me the swimming pools nearby")
        self.assertEqual(command["amenity_layers"], [])
        self.assertIn("swimming", command["unread"])


if __name__ == "__main__":
    unittest.main()


class FactGuardTests(unittest.TestCase):
    """The guard is what makes a language model safe to put in front of a search."""

    SPOKEN = ("My budget is thirty-five hundred dollars, I need at least six hundred "
              "square feet near SGInnovate, under twenty minutes")

    def test_a_faithful_proposal_is_accepted(self) -> None:
        # This is the real reply gemma4:e2b returned for this sentence.
        guard = voice.verify_proposal(self.SPOKEN, {
            "monthly_budget": 3500, "minimum_sqft": 600, "bedrooms": None,
            "workplace": "SGInnovate", "maximum_commute_minutes": 20,
            "building": None, "amenities": [],
        })
        self.assertEqual(guard["rejected"], [])
        self.assertEqual(guard["accepted"]["monthly_budget"], 3500)
        self.assertEqual(guard["accepted"]["workplace"], "SGInnovate")

    def test_a_number_nobody_said_is_rejected(self) -> None:
        guard = voice.verify_proposal(self.SPOKEN, {"monthly_budget": 5000})
        self.assertIsNone(guard["accepted"]["monthly_budget"])
        self.assertEqual(guard["rejected"][0]["reason"], "number_not_spoken")

    def test_an_invented_workplace_is_rejected(self) -> None:
        guard = voice.verify_proposal(self.SPOKEN, {"workplace": "Raffles Place"})
        self.assertIsNone(guard["accepted"]["workplace"])
        self.assertEqual(guard["rejected"][0]["reason"], "not_in_transcript")

    def test_an_amenity_nobody_asked_for_is_rejected(self) -> None:
        guard = voice.verify_proposal("show me gyms nearby", {"amenities": ["fitness", "school"]})
        self.assertEqual(guard["amenity_layers"], ["fitness"])
        self.assertEqual(guard["rejected"][0]["field"], "amenities")

    def test_a_building_nobody_named_never_moves_the_map(self) -> None:
        guard = voice.verify_proposal("find me something cheap", {"building": "Marina One Residences"})
        self.assertEqual(guard["building_matches"], [])
        self.assertEqual(guard["rejected"][0]["reason"], "not_in_transcript")

    def test_rules_still_answer_when_the_model_gives_nothing(self) -> None:
        command = voice.merge_with_rules(self.SPOKEN, None)
        self.assertEqual(command["rental_filters"]["monthly_budget"], 3500)
        self.assertEqual(command["field_sources"]["monthly_budget"], "rules")

    def test_a_hallucination_cannot_survive_the_merge(self) -> None:
        command = voice.merge_with_rules(self.SPOKEN, {"monthly_budget": 9000, "bedrooms": 3})
        # The rules found 3500; neither 9000 nor an unspoken bedroom count stands.
        self.assertEqual(command["rental_filters"]["monthly_budget"], 3500)
        self.assertIsNone(command["rental_filters"]["bedrooms"])
        reasons = {item["reason"] for item in command["model_rejections"]}
        self.assertEqual(reasons, {"number_not_spoken"})

    def test_the_model_can_win_where_the_rules_are_silent(self) -> None:
        # Phrasing the regexes do not cover, with a number that was genuinely said.
        spoken = "I can go as high as 4200 for the right place"
        command = voice.merge_with_rules(spoken, {"monthly_budget": 4200})
        self.assertEqual(command["rental_filters"]["monthly_budget"], 4200)
        self.assertEqual(command["field_sources"]["monthly_budget"], "nosana")


class VoiceConversationContractTests(unittest.TestCase):
    """The spoken flow must collect a full brief before searching, and never guess."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(
            encoding="utf-8"
        )

    def test_each_utterance_refines_the_shortlist(self) -> None:
        # The shortlist narrows as the conversation goes, rather than waiting for
        # a complete brief: say an area, then a size, then a budget.
        self.assertIn("const REQUIRED_SLOTS = ['monthly_budget', 'minimum_sqft', 'bedrooms', 'maximum_commute_minutes']", self.html)
        self.assertIn("function missingSlots", self.html)
        self.assertIn("function describeCriteria", self.html)
        # Still-open fields are reported, never used to block the search.
        self.assertIn("Still open:", self.html)
        self.assertIn("await search();", self.html)

    def test_an_utterance_that_changes_nothing_does_not_research(self) -> None:
        self.assertIn("Nothing in that changed the search.", self.html)

    def test_an_area_moves_the_map_before_the_search_returns(self) -> None:
        self.assertIn("function flyToArea", self.html)
        self.assertIn("/api/area?name=", self.html)
        self.assertIn("if (read.fields.area) await flyToArea(read.fields.area);", self.html)
        # An area the snapshot cannot place is said aloud, not guessed at.
        self.assertIn("I could not place ${name} on the map", self.html)

    def test_every_required_field_has_a_spoken_question(self) -> None:
        for field in ("monthly_budget", "minimum_sqft", "bedrooms", "maximum_commute_minutes"):
            self.assertIn(f"{field}: '", self.html.split("const SLOT_QUESTIONS")[1][:600])

    def test_model_values_are_range_checked_before_use(self) -> None:
        self.assertIn("const SLOT_RULES", self.html)
        # Unknown keys are dropped rather than accepted.
        self.assertIn("for (const [key, rule] of Object.entries(SLOT_RULES))", self.html)
        self.assertIn("if (value !== null) fields[key] = value;", self.html)

    def test_district_is_a_real_editable_field(self) -> None:
        self.assertIn('name="district"', self.html)
        self.assertIn("district: v => {", self.html)

    def test_amenity_commands_need_a_selected_property(self) -> None:
        self.assertIn("function runAmenityCommand", self.html)
        self.assertIn("Select a property first, then ask what is around it.", self.html)
        self.assertIn("sourced positions, not routes", self.html)

    def test_amenity_intent_has_a_deterministic_fallback(self) -> None:
        # The model misses phrasings like "what are the bus stops near here".
        self.assertIn("function amenityFromWords", self.html)
        self.assertIn("AMENITY_WORDS", self.html)

    def test_nosana_failure_falls_back_to_the_typed_parser(self) -> None:
        self.assertIn("Nosana unavailable (", self.html)
        self.assertIn("read with the built-in parser instead", self.html)


class SpeechWindowTests(unittest.TestCase):
    """A full brief has pauses in it; the window must not close on the first one."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(
            encoding="utf-8"
        )

    def test_recognition_continues_across_pauses(self) -> None:
        self.assertIn("recognition.continuous = true;", self.html)
        self.assertNotIn("recognition.continuous = false;", self.html)

    def test_a_quiet_gap_closes_the_window_not_a_pause(self) -> None:
        self.assertIn("const QUIET_MS = 3500;", self.html)
        self.assertIn("restartQuietTimer", self.html)
        # Speech of any kind reopens the window.
        self.assertIn("// Any speech at all — even a half word — keeps the window open.", self.html)

    def test_the_session_cannot_run_forever(self) -> None:
        self.assertIn("const MAX_SESSION_MS = 45000;", self.html)
        self.assertIn("setTimeout(finish, MAX_SESSION_MS)", self.html)

    def test_the_speaker_is_told_pauses_are_allowed(self) -> None:
        self.assertIn("pauses are fine", self.html)
        self.assertIn("still listening", self.html)


class NoPreferenceTests(unittest.TestCase):
    """'Any' is an answer. Without this the agent asks for bedrooms forever."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(
            encoding="utf-8"
        )

    def test_no_preference_is_recognised(self) -> None:
        self.assertIn("const NO_PREFERENCE", self.html)
        for form in ("don", "matter", "flexible", "no preference"):
            self.assertIn(form, self.html.split("const NO_PREFERENCE")[1][:400])

    def test_a_declined_field_is_detected_next_to_its_own_word(self) -> None:
        # Proximity matters: "any time" near a commute must not blank bedrooms.
        self.assertIn("function declinedFields", self.html)
        self.assertIn("const FIELD_WORDS", self.html)

    def test_declining_stores_the_empty_value_the_form_submits(self) -> None:
        self.assertIn("if (read.fields[key] === undefined) read.fields[key] = '';", self.html)

    def test_the_model_is_told_any_is_expressible(self) -> None:
        self.assertIn('or the string "any" when the user says bedrooms do not matter', self.html)


class PersistentVoiceTests(unittest.TestCase):
    """The microphone is a toggle: it keeps listening so the map can be refined by talking."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(
            encoding="utf-8"
        )

    def test_the_microphone_is_held_open_until_toggled_off(self) -> None:
        self.assertIn("let voiceHeldOpen = false;", self.html)
        self.assertIn("if (voiceHeldOpen) setTimeout(() => { if (voiceHeldOpen) startListening(); }, 250);", self.html)
        self.assertIn("stopVoice('You turned the microphone off.')", self.html)

    def test_a_real_fault_ends_the_session_rather_than_spinning(self) -> None:
        # Retrying a refused microphone forever would just spin.
        self.assertIn("voiceHeldOpen = false;", self.html.split("if (failure) {")[1][:400])

    def test_the_held_state_is_visible(self) -> None:
        self.assertIn(".mic.held", self.html)
        self.assertIn("function updateMicAffordance", self.html)

    def test_leaving_the_page_closes_the_microphone(self) -> None:
        self.assertIn("window.addEventListener('pagehide', () => stopVoice(''));", self.html)

    def test_area_search_is_offered_to_the_model_and_the_form(self) -> None:
        self.assertIn('name="area"', self.html)
        self.assertIn("area (string, a Singapore place or neighbourhood", self.html)
