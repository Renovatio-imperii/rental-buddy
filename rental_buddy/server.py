"""Zero-dependency Rental Buddy web app and shared JSON-board coordinator."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sqlite3
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .adapters import geocoding as geocoding_adapter
from .adapters import local_locations, onemap as onemap_adapter
from .adapters.routing import RouteRequest
from .board import (BoardError, claim_task, integrate_task, load_board, release_task,
                    review_task, update_task)
from .config import DEFAULT_STATIC_DIR, PROJECT_ROOT, load_env_file
from .engine import RentalSearch, database_stats, recommend
from .voice import interpret as interpret_voice
from .lifestyle import (
    FILTERS_BY_KEY,
    UNKNOWN_POLICIES,
    apply_filters,
    describe_filters,
    parse_preferences,
)
from .adapters import nosana_voice
from .places_store import amenities_for_project
from .restaurant_store import discover_for_project
from .school_store import schools_for_project
from .fitness_store import fitness_for_project


class RentalBuddyHandler(BaseHTTPRequestHandler):
    server_version = "RentalBuddy/0.1"

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _raw_body(self, limit: int) -> bytes:
        """Read a binary request body, refusing anything over the limit.

        The recording is held only for the length of this request: it is never
        written to disk and never logged.
        """
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > limit:
            return b""
        return self.rfile.read(length)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_json({"ok": True})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/":
                self._send_file(DEFAULT_STATIC_DIR / "index.html")
                return
            if parsed.path == "/api/health":
                self._send_json({"status": "ok", "rental_data": database_stats(), "board_revision": load_board()["revision"]})
                return
            if parsed.path == "/api/config":
                # Browser-side map credentials come from the environment, never the
                # repository. Google's 3D Tiles are fetched by the browser, so the
                # key is necessarily visible to it: restrict it by HTTP referrer.
                key = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
                ion = os.getenv("CESIUM_ION_TOKEN", "").strip()
                self._send_json({
                    "google_maps_api_key": key,
                    "photorealistic_3d": bool(key),
                    "cesium_ion_token": ion,
                    "ion_buildings": bool(ion),
                    # Voice is offered only when a Nosana speech endpoint is
                    # configured. No endpoint means the mic stays visibly off
                    # rather than looking functional and failing on click.
                    "voice_configured": nosana_voice.is_configured(),
                    # The browser calls the Nosana language endpoint itself: the
                    # sandbox has no route to it, and the node needs no credential.
                    "nosana": nosana_voice.browser_config(),
                })
                return
            if parsed.path == "/api/voice/health":
                # The console asks this before offering the microphone, so a
                # service we have not actually reached must never read as ready.
                self._send_json(nosana_voice.health())
                return
            if parsed.path == "/api/board":
                self._send_json(load_board())
                return
            if parsed.path == "/api/recommendations":
                query = parse_qs(parsed.query)
                bedrooms = _optional_int(query.get("bedrooms", [None])[0])
                commute = _optional_int(query.get("maximum_commute_minutes", [None])[0])
                search = RentalSearch(
                    monthly_budget=float(query.get("monthly_budget", [3500])[0]),
                    minimum_sqft=float(query.get("minimum_sqft", [600])[0]),
                    bedrooms=bedrooms,
                    workplace=str(query.get("workplace", [""])[0]),
                    maximum_commute_minutes=commute,
                    limit=int(query.get("limit", [4])[0]),
                )
                # District is not a ranking input, so it is applied as a filter on
                # the ranked result rather than changing how candidates are scored.
                # A wider pull is requested first so filtering cannot silently
                # return fewer than the caller asked for.
                districts = _districts(query.get("district", [None])[0])
                if districts:
                    result = recommend(replace(search, limit=min(20, max(search.limit * 5, 20))))
                    kept = [c for c in result["candidates"] if _district_of(c) in districts]
                    result["candidates"] = kept[: search.limit]
                    result["summary"]["district_filter"] = {
                        "requested": sorted(districts),
                        "matched": len(kept),
                        "source": "district recorded on the packaged rent estimate",
                    }
                else:
                    result = recommend(search)
                preferences = parse_preferences({
                    key: query.get(key, [None])[0] for key in FILTERS_BY_KEY
                })
                if preferences:
                    # Amenity filters need amenity evidence, so attach the packaged
                    # snapshots before judging. A candidate the snapshot cannot
                    # resolve keeps its unresolved state and is reported as
                    # unevaluable rather than quietly failing the filter.
                    if any(key in AMENITY_FILTER_KEYS for key in preferences):
                        _attach_offline_amenities(result)
                    policy = str(query.get("unknown_policy", ["keep"])[0])
                    result = apply_filters(result, preferences, unknown_policy=policy)
                self._send_json(result)
                return
            if parsed.path == "/api/lifestyle-filters":
                # The interface reads filter definitions rather than restating them.
                self._send_json({"filters": describe_filters(), "unknown_policies": list(UNKNOWN_POLICIES)})
                return
            if parsed.path == "/api/amenities":
                # Bus, rail, shops, and schools from the packaged snapshots, so the
                # map works inside the sandbox, which has no outbound internet.
                query = parse_qs(parsed.query)
                project = str(query.get("project", [""])[0]).strip()
                if not project:
                    raise ValueError("project is required")
                self._send_json(amenities_for_project(
                    project,
                    radius_m=float(query.get("radius_m", [1000])[0]),
                    limit=int(query.get("limit", [5])[0]),
                ))
                return
            if parsed.path == "/api/restaurants":
                query = parse_qs(parsed.query)
                project = str(query.get("project", [""])[0]).strip()
                if not project:
                    raise ValueError("project is required")
                self._send_json(discover_for_project(
                    project,
                    radius_m=int(query.get("radius_m", [1500])[0]),
                    limit=int(query.get("limit", [30])[0]),
                ))
                return
            if parsed.path == "/api/commutes":
                query = parse_qs(parsed.query)
                workplace_name = str(query.get("workplace", [""])[0]).strip()
                projects = [str(value).strip() for value in query.get("project", []) if str(value).strip()]
                if not workplace_name or not projects:
                    raise ValueError("workplace and at least one project are required")
                workplace = geocoding_adapter.geocode(workplace_name)
                if workplace.get("status") != "verified" and workplace_name.casefold() == "sginnovate":
                    # Offline fallback captured and verified in the checked-in
                    # enrichment artifact on 2026-08-29. It is a location fix,
                    # not a live route and is only valid for this exact label.
                    workplace = {
                        "status": "verified",
                        "provider": "packaged_verified_geocode",
                        "source": "artifacts/enrichment/enrichment-20260829T061810Z.json",
                        "checked_at": "2026-08-29T06:17:53.453014+00:00",
                        "latitude": 1.2881219,
                        "longitude": 103.847603,
                    }
                if workplace.get("status") != "verified":
                    self._send_json({"status": "unresolved",
                                     "reason": f"workplace_{workplace.get('reason', 'unresolved')}",
                                     "provider": workplace.get("provider"), "commutes": []})
                    return
                commutes = []
                for project in projects[:8]:
                    origin = local_locations.lookup_project(project)
                    if origin.get("status") != "verified":
                        commutes.append({"project": project, "status": "unresolved",
                                         "reason": "project_location_unresolved"})
                        continue
                    route = onemap_adapter.public_transport_route(RouteRequest(
                        origin_latitude=origin["latitude"], origin_longitude=origin["longitude"],
                        destination_latitude=workplace["latitude"], destination_longitude=workplace["longitude"],
                    ))
                    if route.get("status") != "verified" and workplace_name.casefold() == "sginnovate":
                        artifact = PROJECT_ROOT / "artifacts" / "enrichment" / "enrichment-20260829T061810Z.json"
                        try:
                            cached_result = json.loads(artifact.read_text(encoding="utf-8")).get("result", {})
                            cached_candidate = next(
                                candidate for candidate in cached_result.get("candidates", [])
                                if str(candidate.get("normalized_building") or candidate.get("building") or "").upper()
                                == project.upper()
                            )
                            cached_commute = cached_candidate.get("commute") or {}
                            if cached_commute.get("status") == "verified" and cached_commute.get("mode") == "public_transport":
                                route = {
                                    "status": "verified",
                                    "provider": cached_commute.get("provider") or "onemap_routing",
                                    "source": cached_commute.get("source"),
                                    "checked_at": cached_commute.get("checked_at"),
                                    "duration_minutes": cached_commute.get("minutes"),
                                    "mode": "public_transport",
                                    "cache_state": "same_day_verified_fallback",
                                }
                        except (OSError, ValueError, StopIteration, TypeError):
                            pass
                    commutes.append({"project": project, **route})
                self._send_json({
                    "status": "verified",
                    "estimate_semantics": "onemap_public_transport_route",
                    "workplace": {"label": workplace_name, "latitude": workplace["latitude"],
                                  "longitude": workplace["longitude"], "provider": workplace.get("provider")},
                    "commutes": commutes,
                })
                return
            if parsed.path == "/api/schools":
                query = parse_qs(parsed.query)
                project = str(query.get("project", [""])[0]).strip()
                if not project:
                    raise ValueError("project is required")
                self._send_json(schools_for_project(
                    project,
                    radius_m=int(query.get("radius_m", [3000])[0]),
                    limit=int(query.get("limit", [30])[0]),
                ))
                return
            if parsed.path == "/api/fitness":
                query = parse_qs(parsed.query)
                project = str(query.get("project", [""])[0]).strip()
                if not project:
                    raise ValueError("project is required")
                self._send_json(fitness_for_project(
                    project,
                    radius_m=int(query.get("radius_m", [3000])[0]),
                    limit=int(query.get("limit", [30])[0]),
                ))
                return
            self.send_error(HTTPStatus.NOT_FOUND)
        except (ValueError, BoardError, FileNotFoundError) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:  # Keep the hackathon service observable instead of silently failing.
            self._send_json({"error": str(exc), "type": type(exc).__name__}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/voice/transcribe":
            self._voice_transcribe()
            return
        if parsed.path == "/api/voice/interpret":
            self._voice_interpret()
            return
        try:
            body = self._body()
            if parsed.path == "/api/board/claim":
                result = claim_task(
                    body["task_id"], body["participant_id"], int(body["expected_revision"]),
                    body.get("session_id"), body.get("machine_id"),
                )
            elif parsed.path == "/api/board/update":
                result = update_task(
                    body["task_id"], body["participant_id"], body["claim_id"],
                    int(body["expected_revision"]), body["status"], body.get("summary", ""),
                )
            elif parsed.path == "/api/board/release":
                result = release_task(
                    body["task_id"], body["released_by_participant_id"],
                    int(body["expected_revision"]), body.get("reason", ""),
                )
            elif parsed.path == "/api/board/review":
                result = review_task(
                    body["task_id"], body["reviewer_participant_id"], int(body["expected_revision"]),
                    body["decision"], body.get("summary", ""),
                )
            elif parsed.path == "/api/board/integrate":
                result = integrate_task(
                    body["task_id"], body["integrator_participant_id"], int(body["expected_revision"]),
                    body["integration_commit"],
                )
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send_json(result)
        except (KeyError, TypeError, ValueError, BoardError) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.CONFLICT)
        except Exception as exc:
            self._send_json({"error": str(exc), "type": type(exc).__name__}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _voice_transcribe(self) -> None:
        """Carry one recording to the Nosana speech service and return a proposal.

        The response contains a transcript and the interpreted command, never
        the audio. A failure anywhere in the chain comes back as an unresolved
        transcription so the console can explain it and fall back to typing.
        """
        request_id = uuid.uuid4().hex
        content_type = self.headers.get("Content-Type", "application/octet-stream")
        duration = self.headers.get("X-Audio-Duration-Seconds")
        try:
            audio_duration = float(duration) if duration else None
        except ValueError:
            audio_duration = None

        audio = self._raw_body(nosana_voice.MAX_AUDIO_BYTES)
        if not audio:
            self._send_json({
                "transcription": {
                    "status": "unresolved", "provider": "nosana",
                    "reason": "audio_too_large" if self.headers.get("Content-Length") else "empty_body",
                    "request_id": request_id,
                },
                "command": None,
            }, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return

        transcription = nosana_voice.transcribe(
            audio, content_type, request_id=request_id, audio_duration_seconds=audio_duration
        )
        del audio  # Drop the recording as soon as the request is answered.

        if transcription["status"] != "verified":
            self._send_json({"transcription": transcription, "command": None},
                            HTTPStatus.SERVICE_UNAVAILABLE)
            return

        command = interpret_voice(
            transcription["payload"], request_id=request_id, transcription=transcription
        )
        self._send_json({"transcription": transcription, "command": command})

    def _voice_interpret(self) -> None:
        """Parse a transcript the renter typed or corrected, with no audio involved."""
        try:
            body = self._body()
        except (json.JSONDecodeError, ValueError):
            self._send_json({"error": "invalid_json"}, HTTPStatus.BAD_REQUEST)
            return
        transcript = str(body.get("transcript", ""))[:1000]
        self._send_json({
            "transcription": {"status": "verified", "provider": "typed", "source": "console"},
            "command": interpret_voice(transcript, request_id=body.get("request_id")),
        })

    def log_message(self, format: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {format % args}")


# Filters whose evidence lives in the amenity snapshots rather than the rent model.
AMENITY_FILTER_KEYS = {"grocery_within_m", "mrt_within_m", "bus_within_m"}


def _attach_offline_amenities(result: dict) -> None:
    """Fill each candidate's nearby block from the packaged snapshots.

    Live enrichment already present on a candidate is never overwritten, and a
    project the address snapshot cannot resolve keeps an unresolved block so the
    filters report it as unevaluable instead of failing it.
    """
    for candidate in result.get("candidates", []):
        if (candidate.get("nearby") or {}).get("status") in {"verified", "unresolved"}:
            continue
        project = candidate.get("normalized_building") or candidate.get("building") or ""
        try:
            looked_up = amenities_for_project(project)
        except (ValueError, sqlite3.Error, OSError) as exc:
            candidate["nearby"] = {
                "status": "unresolved",
                "provider": "packaged_snapshots",
                "reason": type(exc).__name__,
            }
            continue
        candidate["nearby"] = looked_up["nearby"]
        if (candidate.get("location") or {}).get("status") != "verified":
            candidate["location"] = looked_up["location"]


def _districts(value: object) -> set[str]:
    """Parse a district filter: "15", "D15", "15,16", "district 15"."""
    found: set[str] = set()
    for token in re.findall(r"\d{1,2}", str(value or "")):
        number = int(token)
        if 1 <= number <= 28:
            found.add(f"{number:02d}")
    return found


def _district_of(candidate: dict) -> str:
    raw = str(candidate.get("district") or "").strip()
    return f"{int(raw):02d}" if raw.isdigit() else raw


def _optional_int(value: object) -> int | None:
    if value in {None, "", "any", "null"}:
        return None
    return int(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Rental Buddy and the shared team board")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    # A key in .env is useless if the process never reads it.
    loaded = load_env_file()
    if loaded:
        print(f"Loaded from .env: {', '.join(loaded)}")
    server = ThreadingHTTPServer((args.host, args.port), RentalBuddyHandler)
    print(f"Rental Buddy listening on http://{args.host}:{args.port}")
    print("Health: /api/health | Recommendations: /api/recommendations | Schools: /api/schools | Restaurants: /api/restaurants | Board: /api/board")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
