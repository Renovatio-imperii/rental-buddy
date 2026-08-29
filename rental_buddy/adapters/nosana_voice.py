"""Speech-to-text through a Whisper-compatible service deployed on Nosana.

Nosana runs the GPU container; this adapter only carries one short recording to
it and brings back a transcript. It follows the same rule as every other live
adapter here: a real answer keeps provider, source, and checked time, and any
failure stays ``unresolved`` rather than becoming a guessed transcript. There is
no offline fallback that invents words, because a fabricated transcript would
put sentences in the renter's mouth and drive a real search from them.

Configuration is deliberately absent by default. With no endpoint set the
adapter reports ``missing_endpoint`` and the interface keeps the microphone
switched off, so the control can never look functional while connected to
nothing.

Audio handling: the recording is held in memory for the length of one request
and never written to disk, never logged, and never echoed back in an error. The
Nosana management API key is not sent here — that key administers deployments,
while the deployed service has its own endpoint contract.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from time import monotonic
from typing import Any

from .base import unresolved, verified

PROVIDER = "nosana"

# Nosana exposes a deployed container's port as an HTTPS service endpoint; the
# Whisper-compatible image serves the OpenAI transcription route beneath it.
TRANSCRIBE_PATH = "/v1/audio/transcriptions"
HEALTH_PATH = "/health"

# Accepted browser recordings. MediaRecorder emits webm/ogg on Chrome and
# Firefox and mp4 on Safari; anything else is refused here rather than being
# forwarded to burn GPU credits on a format the service will reject.
ALLOWED_CONTENT_TYPES = {
    "audio/webm",
    "audio/ogg",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
}
MAX_AUDIO_BYTES = 4 * 1024 * 1024
MIN_AUDIO_BYTES = 1024  # Below this the clip is silence or a stalled recorder.

_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
}


def endpoint() -> str:
    return os.getenv("NOSANA_STT_ENDPOINT", "").strip().rstrip("/")


def model_name() -> str:
    return os.getenv("NOSANA_STT_MODEL", "Systran/faster-whisper-small").strip()


def deployment_id() -> str | None:
    return os.getenv("NOSANA_DEPLOYMENT_ID", "").strip() or None


def timeout_seconds() -> int:
    try:
        return max(1, int(os.getenv("NOSANA_STT_TIMEOUT_SECONDS", "20")))
    except ValueError:
        return 20


def is_configured() -> bool:
    return bool(endpoint())


# --- Nosana language endpoint -------------------------------------------------
#
# The deployed Nosana node runs Ollama with an OpenAI-compatible API, not a
# speech service: a transcription request there is rejected with
# "model 'Systran/faster-whisper-small' not found". Speech-to-text therefore
# happens in the browser, and Nosana does the language work it can actually do —
# turning a spoken sentence into the search fields.
#
# The Daytona sandbox has no outbound route to the node, so the browser calls it
# directly. These helpers exist to hand the browser a configured endpoint rather
# than hard-coding one in the page, and to describe the deployment for evidence.

def language_endpoint() -> str:
    return os.getenv("NOSANA_ENDPOINT", "").strip().rstrip("/")


def language_model() -> str:
    return os.getenv("NOSANA_MODEL", "").strip()


def language_is_configured() -> bool:
    return bool(language_endpoint() and language_model())


def browser_config() -> dict[str, Any]:
    """What the page needs to call Nosana itself, plus how to behave without it.

    No credential is included: the node is called unauthenticated, so nothing
    secret reaches the browser. If the endpoint is unset the page keeps voice
    visibly off instead of appearing to work.
    """
    return {
        "endpoint": language_endpoint(),
        "model": language_model(),
        "deployment_id": deployment_id(),
        "configured": language_is_configured(),
        "chat_path": "/v1/chat/completions",
        "timeout_seconds": timeout_seconds(),
    }


def _multipart(audio: bytes, content_type: str, filename: str) -> tuple[bytes, str]:
    """Build one multipart body by hand; the project ships no requests library."""
    boundary = f"----RentalBuddyVoice{uuid.uuid4().hex}"
    line_break = b"\r\n"
    parts: list[bytes] = []

    def field(name: str, value: str) -> None:
        parts.extend([
            f"--{boundary}".encode(),
            line_break,
            f'Content-Disposition: form-data; name="{name}"'.encode(),
            line_break * 2,
            value.encode("utf-8"),
            line_break,
        ])

    parts.extend([
        f"--{boundary}".encode(),
        line_break,
        f'Content-Disposition: form-data; name="file"; filename="{filename}"'.encode(),
        line_break,
        f"Content-Type: {content_type}".encode(),
        line_break * 2,
        audio,
        line_break,
    ])
    field("model", model_name())
    field("response_format", "json")
    # English keeps the demo predictable. Remove this to let the model detect the
    # language, but re-measure accuracy on Singapore place names before doing so.
    field("language", "en")
    parts.extend([f"--{boundary}--".encode(), line_break])
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def validate_audio(audio: bytes, content_type: str) -> str | None:
    """Return a refusal reason, or None when the clip is worth sending."""
    base_type = (content_type or "").split(";")[0].strip().lower()
    if base_type not in ALLOWED_CONTENT_TYPES:
        return "unsupported_audio_type"
    if len(audio) > MAX_AUDIO_BYTES:
        return "audio_too_large"
    if len(audio) < MIN_AUDIO_BYTES:
        return "audio_too_short"
    return None


def transcribe(
    audio: bytes,
    content_type: str = "audio/webm",
    request_id: str | None = None,
    audio_duration_seconds: float | None = None,
) -> dict[str, Any]:
    """Send one recording to the Nosana speech service and return a transcript.

    The returned dictionary never contains the audio, and an unresolved result
    never contains a partial or invented transcript.
    """
    request_id = request_id or uuid.uuid4().hex
    common = {
        "request_id": request_id,
        "model": model_name(),
        "deployment_id": deployment_id(),
        "audio_duration_seconds": audio_duration_seconds,
    }

    target = endpoint()
    if not target:
        return unresolved(PROVIDER, "missing_endpoint", **common)

    refusal = validate_audio(audio, content_type)
    if refusal:
        return unresolved(PROVIDER, refusal, audio_bytes=len(audio), **common)

    base_type = content_type.split(";")[0].strip().lower()
    body, multipart_type = _multipart(
        audio, base_type, f"utterance.{_EXTENSIONS.get(base_type, 'webm')}"
    )
    request = urllib.request.Request(
        f"{target}{TRANSCRIBE_PATH}",
        data=body,
        headers={"Content-Type": multipart_type, "Accept": "application/json"},
        method="POST",
    )
    # Some deployments put a token in front of the exposed port. This is the
    # service's own token, never the Nosana management API key.
    service_token = os.getenv("NOSANA_STT_TOKEN", "").strip()
    if service_token:
        request.add_header("Authorization", f"Bearer {service_token}")

    started = monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds()) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # 503 while a deployment is still loading its model is worth telling the
        # renter apart from a hard failure, so it keeps its own reason.
        reason = "service_warming_up" if exc.code == 503 else f"http_{exc.code}"
        return unresolved(PROVIDER, reason, latency_ms=_elapsed(started), **common)
    except urllib.error.URLError as exc:
        return unresolved(
            PROVIDER, f"network_{type(exc.reason).__name__}", latency_ms=_elapsed(started), **common
        )
    except TimeoutError:
        return unresolved(PROVIDER, "timeout", latency_ms=_elapsed(started), **common)
    except json.JSONDecodeError:
        return unresolved(PROVIDER, "invalid_json", latency_ms=_elapsed(started), **common)

    latency_ms = _elapsed(started)
    text = ""
    if isinstance(payload, dict):
        text = str(payload.get("text") or "").strip()
    if not text:
        # The service answered but heard nothing. That is a real, honest outcome
        # and must not be dressed up as a transcript.
        return unresolved(PROVIDER, "empty_transcript", latency_ms=latency_ms, **common)

    return verified(
        PROVIDER,
        f"{target}{TRANSCRIBE_PATH}",
        text,
        latency_ms=latency_ms,
        language=payload.get("language") if isinstance(payload, dict) else None,
        **common,
    )


def health() -> dict[str, Any]:
    """Report whether the Nosana deployment is reachable and loaded.

    The interface calls this to decide whether the microphone may be offered at
    all, so it must never optimistically report a service it has not reached.
    """
    target = endpoint()
    if not target:
        return unresolved(PROVIDER, "missing_endpoint", configured=False)

    request = urllib.request.Request(
        f"{target}{HEALTH_PATH}", headers={"Accept": "application/json"}
    )
    started = monotonic()
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            reachable = 200 <= response.status < 300
    except urllib.error.HTTPError as exc:
        reason = "service_warming_up" if exc.code == 503 else f"http_{exc.code}"
        return unresolved(PROVIDER, reason, configured=True, latency_ms=_elapsed(started))
    except (urllib.error.URLError, TimeoutError) as exc:
        return unresolved(
            PROVIDER, f"network_{type(exc).__name__}", configured=True, latency_ms=_elapsed(started)
        )

    if not reachable:
        return unresolved(PROVIDER, "unhealthy", configured=True, latency_ms=_elapsed(started))
    return verified(
        PROVIDER,
        f"{target}{HEALTH_PATH}",
        {"healthy": True},
        configured=True,
        model=model_name(),
        deployment_id=deployment_id(),
        latency_ms=_elapsed(started),
    )


def _elapsed(started: float) -> int:
    return int((monotonic() - started) * 1000)
