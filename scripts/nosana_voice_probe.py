"""Run spoken briefs against the live Nosana node and record redacted evidence.

This is the sponsor proof for the voice layer: a real request to a real GPU
deployment, with the model's own reply, the guard's verdict on it, and the
timing. It writes one artifact under ``artifacts/nosana-voice/``.

The endpoint is redacted in the artifact. The deployment is unauthenticated, so
publishing the full host would let anyone spend the team's credits.

    python3 scripts/nosana_voice_probe.py
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rental_buddy import voice  # noqa: E402
from rental_buddy.adapters import nosana_voice  # noqa: E402
from rental_buddy.config import PROJECT_ROOT, load_env_file  # noqa: E402

SYSTEM_PROMPT = (
    "Extract rental search fields from the sentence. Reply with ONLY a JSON object, "
    "no prose, no code fence. Keys: monthly_budget (number|null), minimum_sqft "
    "(number|null), bedrooms (integer|null), workplace (string|null), "
    "maximum_commute_minutes (integer|null), building (string|null), amenities "
    "(array of: transit, rail, grocery, restaurant, fitness, school). Use null for "
    "anything the sentence does not state. Never invent a value."
)

UTTERANCES = [
    "My budget is thirty-five hundred dollars, I need at least six hundred square feet "
    "near SGInnovate, under twenty minutes",
    "Two bedroom under four thousand a month near Raffles Place within twenty five minutes",
    "Go to Marina One Residences and show groceries and gyms within one kilometre",
    "Show me The Sail at Marina Bay and nearby MRT and restaurants",
    "I can go as high as 4200 for the right place",
]


def redact(endpoint: str) -> str:
    match = re.match(r"(https?://)([^.]{0,8})[^.]*(\..*)", endpoint)
    return f"{match.group(1)}{match.group(2)}…{match.group(3)}" if match else "…"


def ask(endpoint: str, model: str, utterance: str, timeout: int) -> dict:
    body = json.dumps({
        "model": model,
        "temperature": 0,
        # gemma4:e2b reasons before answering and returns that thinking in a
        # separate field. Too small a budget truncates it before any answer.
        "max_tokens": 2000,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": utterance},
        ],
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{endpoint}/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = monotonic()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    latency_ms = int((monotonic() - started) * 1000)
    message = payload["choices"][0]["message"]
    return {
        "latency_ms": latency_ms,
        "content": message.get("content") or "",
        "reasoning_chars": len(message.get("reasoning") or ""),
        "finish_reason": payload["choices"][0].get("finish_reason"),
        "usage": payload.get("usage"),
    }


def parse_json_reply(content: str) -> dict | None:
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    brace = re.search(r"\{.*\}", text, re.DOTALL)
    if not brace:
        return None
    try:
        return json.loads(brace.group(0))
    except json.JSONDecodeError:
        return None


def main() -> int:
    load_env_file()
    endpoint = nosana_voice.language_endpoint()
    model = nosana_voice.language_model()
    if not endpoint or not model:
        print("NOSANA_ENDPOINT and NOSANA_MODEL must be set in .env", file=sys.stderr)
        return 2

    print(f"node    {redact(endpoint)}")
    print(f"model   {model}\n")

    runs = []
    for utterance in UTTERANCES:
        print(f"» {utterance}")
        try:
            reply = ask(endpoint, model, utterance, nosana_voice.timeout_seconds() * 6)
        except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as exc:
            print(f"  unresolved: {type(exc).__name__}\n")
            runs.append({"utterance": utterance, "status": "unresolved",
                         "reason": type(exc).__name__})
            continue

        proposal = parse_json_reply(reply["content"])
        command = voice.merge_with_rules(utterance, proposal)
        filters = {key: value for key, value in command["rental_filters"].items()
                   if value is not None}
        print(f"  {reply['latency_ms']} ms · {reply['usage']['completion_tokens']} tokens "
              f"({reply['reasoning_chars']} chars thinking)")
        print(f"  model proposed : {proposal}")
        print(f"  after guard    : {filters}")
        if command["building_matches"]:
            print(f"  building       : {[m['project'] for m in command['building_matches']]}")
        if command["amenity_layers"]:
            print(f"  layers         : {command['amenity_layers']}")
        if command["model_rejections"]:
            print(f"  REJECTED       : {command['model_rejections']}")
        print(f"  field sources  : {command['field_sources']}\n")

        runs.append({
            "utterance": utterance,
            "status": "verified",
            "latency_ms": reply["latency_ms"],
            "finish_reason": reply["finish_reason"],
            "usage": reply["usage"],
            "reasoning_chars": reply["reasoning_chars"],
            "model_proposal": proposal,
            "accepted_filters": filters,
            "building_matches": [m["project"] for m in command["building_matches"]],
            "amenity_layers": command["amenity_layers"],
            "model_rejections": command["model_rejections"],
            "field_sources": command["field_sources"],
        })

    # A synthetic proposal, clearly labelled: it demonstrates the guard on a
    # hallucination rather than waiting for the model to produce one.
    hallucination = {"monthly_budget": 9000, "workplace": "Orchard Road", "bedrooms": 3}
    guard_demo = voice.merge_with_rules(UTTERANCES[0], hallucination)
    print("guard demonstration (synthetic proposal, not a model output)")
    print(f"  proposed : {hallucination}")
    print(f"  rejected : {guard_demo['model_rejections']}")
    print(f"  result   : {{k: v for k, v in guard_demo['rental_filters'].items() if v}}"
          .replace("{k: v for k, v in guard_demo['rental_filters'].items() if v}",
                   str({k: v for k, v in guard_demo["rental_filters"].items() if v})))

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    artifact = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "provider": "nosana",
        "endpoint": redact(endpoint),
        "deployment_id": nosana_voice.deployment_id(),
        "model": model,
        "note": (
            "Real requests to a Nosana GPU deployment running an OpenAI-compatible "
            "API. Speech-to-text is not performed here: this node serves a language "
            "model, and it is used to read a spoken sentence into search fields. "
            "Every field it proposed was checked against the transcript before use."
        ),
        "runs": runs,
        "guard_demonstration": {
            "synthetic": True,
            "note": "Not a model output. Shows what the guard does with invented values.",
            "proposal": hallucination,
            "rejections": guard_demo["model_rejections"],
            "surviving_filters": {k: v for k, v in guard_demo["rental_filters"].items() if v},
        },
    }
    directory = PROJECT_ROOT / "artifacts" / "nosana-voice"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"nosana-voice-{stamp}.json"
    path.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    print(f"\nartifact {path.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
