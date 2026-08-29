# Nosana voice concierge implementation guide

Reviewed: 29 August 2026 (Singapore)

Purpose: give Bryce, Jasper, and later agents a durable implementation plan for a real Nosana-backed voice layer over Rental Buddy and God's Eye.

## Executive decision

Use Nosana for a warm GPU-backed speech-to-text service. Keep the product orchestration in Daytona.

The first shippable interaction is:

> “Hey, go to Marina One Residences and show me what is around it.”

The browser records a short utterance, the Daytona backend forwards it to a long-running Whisper-compatible service deployed on Nosana, and Nosana returns a transcript. Rental Buddy displays that transcript and the interpreted action for confirmation. After confirmation, existing Rental Buddy/God's Eye code resolves the building, moves the map, loads nearby transit, grocery, restaurant, gym and rental evidence, and produces a short factual response. Browser speech synthesis can read the response aloud.

This division is deliberate:

- Nosana provides real sponsor-visible GPU inference.
- Daytona holds credentials, coordinates requests, queries project data, and enforces truth rules.
- God's Eye remains the only map controller.
- The browser handles microphone capture and optional text-to-speech.
- No model is allowed to invent a building, amenity, route, rent, rating or availability claim.

Do not make an Asana dependency for this workflow. The current project context strongly suggests “work in Asana” meant “work in Nosana” or “work in God's Eye.” If the team later wants Asana project-management automation, treat it as a separate integration.

## What Nosana is—and is not

Nosana runs containerized GPU workloads in GPU markets. A deployment describes a job definition, target market, replica count, lifecycle strategy and timeout. Exposed container ports become HTTPS service endpoints. Nosana can therefore host Whisper, faster-whisper, vLLM, Ollama or a custom API container.

Nosana does not understand Rental Buddy's buildings, move Cesium/God's Eye, query our SQLite data, enforce our result contract, or decide whether a statement is supported. Those remain application responsibilities.

Important platform facts from the current documentation:

- Production API base: `https://dashboard.k8s.prd.nos.ci/api`.
- API calls use `Authorization: Bearer <NOSANA_API_KEY>`.
- API keys are created on the Nosana Deploy Account page, with a name and expiry.
- Credits pay for API-key deployments; available credits equal assigned minus reserved minus settled credits.
- Deployments begin as `DRAFT` and must be started.
- Deployment states include `DRAFT`, `STARTING`, `RUNNING`, `STOPPING`, `STOPPED`, `ARCHIVED`, `ERROR`, and `INSUFFICIENT_FUNDS`.
- Job definitions are schema version `0.1`, type `container`, with ordered `ops`.
- A `container/run` operation specifies an image, command, GPU need, exposed ports, resources and optional authentication.
- `validateJobDefinition` from `@nosana/kit` rejects unknown fields and duplicate operation IDs before credits are spent.
- Exposed services support HTTP health checks per port.
- Standard job definitions/results may be public or pinned to IPFS. Confidential jobs keep definitions off public IPFS and send them over an encrypted peer-to-peer connection; the CLI requires the `--confidential` flag.
- GPU market price, availability and queue length are dynamic and must be checked immediately before deployment through the Markets API or Nosana Explore.

## Recommended MVP architecture

```text
Browser microphone
  MediaRecorder: short webm/ogg/wav clip
          |
          v
Daytona Rental Buddy backend
  POST /api/voice/transcribe
  size/type/duration checks • request ID • timeout • no audio logging
          |
          v
Nosana warm STT deployment (GPU)
  faster-whisper/Whisper HTTP service
  POST /v1/audio/transcriptions (or documented custom route)
  GET /health -> 200
          |
          v
transcript + Nosana timing/worker evidence
          |
          v
Deterministic Rental Buddy intent parser
  building search • map action • amenity filters • rental brief fields
          |
          v
Visible transcript and editable confirmation chips
          |
       Confirm
          |
          v
God's Eye + existing Rental Buddy APIs
  resolve building -> flyTo -> load real nearby evidence
          |
          v
Evidence-bounded response -> browser SpeechSynthesis
```

Why this is the preferred first version:

1. It demonstrates a real Nosana request in every voice interaction.
2. A warm endpoint avoids paying the model-loading penalty for each utterance.
3. Deterministic command parsing is faster and safer than asking an LLM to control the map.
4. Browser text-to-speech avoids deploying a second GPU model before the core demo works.
5. Typed input remains a complete fallback if microphone permission, Nosana or audio playback fails.

## Nosana deployment shape

### Phase 1: speech-to-text only

Deploy one GPU container exposing one HTTP API port. Prefer a maintained faster-whisper server image with a pinned immutable version or digest. Confirm its license and API contract before choosing it; do not use an unpinned `latest` image for the final demo.

Target behavior:

- `GET /health` returns 200 only after the model is loaded.
- `POST /v1/audio/transcriptions` accepts one short audio file and returns JSON containing the transcript and language.
- The service rejects oversized or unsupported inputs.
- No recording is written to persistent storage.
- Logs contain request IDs and timings, not audio bytes or transcript text.

Illustrative job definition (validate against the current schema and the chosen image before posting):

```json
{
  "version": "0.1",
  "type": "container",
  "meta": {
    "trigger": "api",
    "system_requirements": { "required_vram": 8 }
  },
  "ops": [
    {
      "type": "container/run",
      "id": "rental-buddy-stt",
      "args": {
        "image": "<PINNED_FASTER_WHISPER_SERVER_IMAGE>",
        "gpu": true,
        "cmd": ["<IMAGE-SPECIFIC-START-COMMAND>"],
        "expose": [
          {
            "port": 8000,
            "health_checks": [
              {
                "type": "http",
                "path": "/health",
                "method": "GET",
                "expected_status": 200,
                "continuous": true
              }
            ]
          }
        ]
      }
    }
  ]
}
```

Placeholders above are intentional. Nosana documents the job schema but does not prescribe the production faster-whisper image for this project. We must select, pin and test one rather than pretending the example is deployable as written.

Recommended deployment settings for the event:

- `replicas`: 1 initially.
- `strategy`: `SIMPLE-EXTEND` for a warm demo service, with active credit monitoring. `SIMPLE` is acceptable for a fixed rehearsal window. `INFINITE` is documented as coming soon and must not be selected.
- `timeout`: cover rehearsal plus judging, with an alarm before expiry.
- `market`: select at deployment time from the Markets API based on queue, availability, VRAM and price; do not hard-code an old market address as “best.”
- health check: continuous `/health` check after model load.

### Phase 2: optional Nosana LLM

Only after voice-to-map works, optionally deploy a small instruction model behind an OpenAI-compatible vLLM endpoint for structured intent extraction or wording. Nosana documents vLLM and LMDeploy as ways to expose OpenAI-compatible APIs.

The LLM must never call the map directly. It may return a proposed JSON command which the Daytona backend validates against a strict schema and displays for confirmation. A deterministic parser remains the fallback.

A 24 GB GPU may be able to co-locate a small/quantized LLM and speech model, but memory and latency must be measured. Nosana supports either multiple services in one container (lowest internal latency, shared failure domain) or multiple operations (separate containers, dependency control, operation-ID hostnames). Start with one STT service; avoid multi-service complexity until the demo path is stable.

## Daytona integration contract

Store these only as Daytona environment secrets/configuration:

- `NOSANA_API_KEY` — server-side only; never ship to the browser.
- `NOSANA_STT_ENDPOINT` — current Nosana node endpoint.
- `NOSANA_DEPLOYMENT_ID` — operational lookup and sponsor proof.
- `NOSANA_STT_TIMEOUT_SECONDS` — suggested initial value: 20.
- Optional application-level endpoint token if the selected service supports one.

Do not put secrets in a job definition that will be published to IPFS, Git, screenshots, board summaries or browser JavaScript. If a private registry or sensitive job definition is necessary, use the confidential-job workflow and verify the exact lifecycle limitations first.

Suggested backend routes:

| Route | Responsibility |
|---|---|
| `POST /api/voice/transcribe` | Validate audio, proxy to Nosana STT, normalize transcript, return redacted Nosana metadata |
| `POST /api/voice/interpret` | Convert transcript into proposed typed command/filters; no map mutation |
| `POST /api/voice/confirm` | Validate user-confirmed command and call the same existing product APIs used by typed UI |
| `GET /api/voice/health` | Report configured/healthy/unavailable without exposing endpoint credentials |

Do not send the Nosana API key to the STT inference endpoint unless that endpoint explicitly uses it. The key manages Nosana deployments via the dashboard API; the deployed service has its own endpoint/API contract.

### Audio input rules

- Maximum utterance: begin with 15 seconds.
- Maximum request size: begin with 4 MB.
- Allow only audio MIME types that the selected service has actually passed in testing.
- Generate an opaque request ID.
- Keep audio in memory or an auto-deleted temporary file.
- Never log the recording, raw multipart body or full transcript.
- Delete temporary audio in a `finally` block.
- Rate-limit by session/IP for the demo.
- Return `413`, `415`, `422`, `502` or `504` distinctly so the UI can explain the failure.

## Voice command contract

The interpreter output should be a proposed command, not an action:

```json
{
  "schema_version": "1.0",
  "request_id": "opaque-id",
  "transcript": "Hey, go to Marina One Residences and show me groceries and gyms nearby",
  "intent": "focus_building",
  "building_query": "Marina One Residences",
  "amenity_filters": ["grocery", "fitness"],
  "radius_m": 1000,
  "rental_filters": {
    "monthly_budget": null,
    "minimum_sqft": null,
    "bedrooms": null,
    "workplace": null,
    "maximum_commute_minutes": null
  },
  "needs_confirmation": true,
  "ambiguities": []
}
```

Supported initial intents:

- `focus_building`: select/fly to a building.
- `show_nearby`: toggle requested amenity layers around the selected building.
- `set_rental_brief`: populate budget, size, bedrooms, workplace and commute chips.
- `compare_buildings`: add named buildings to comparison only after exact/confirmed resolution.
- `explain_selection`: speak a source-grounded summary of the selected building.
- `cancel`: stop pending interpretation or speech.

Rules:

1. Resolve buildings against the existing canonical project/address data, not free-form coordinates from a model.
2. If zero matches: say the building was not found and preserve typed/manual search.
3. If multiple matches: show choices; do not pick silently.
4. Amenity names map to known layers only: transit, MRT, grocery, restaurants, fitness/studios, and any later reviewed layers.
5. Require visible confirmation before changing the map or submitting a rental search.
6. The confirmed command must produce the same existing API request as the equivalent typed controls.

## Evidence-bounded spoken response

Build the spoken answer from structured fields returned by Rental Buddy. Never ask a model to fill missing values.

Safe response pattern:

> “I opened Marina One Residences. Within the selected radius, the current data contains three grocery locations and two fitness locations. Transit routing has not been checked yet.”

The response builder should receive an allow-listed evidence object, such as:

```json
{
  "building": { "name": "...", "address": "...", "postal_code": "..." },
  "rental": { "status": "verified|unresolved", "historical_range": null },
  "commute": { "status": "verified|unresolved", "minutes": null, "provider": null },
  "amenity_counts": { "grocery": 0, "restaurant": 0, "fitness": 0, "transit": 0 },
  "sources": [],
  "warnings": []
}
```

If text-to-speech fails, show the same text and leave the product usable. Browser `speechSynthesis` is sufficient for the MVP and should be labelled as device speech, not a Nosana capability.

## UI state machine

Required states:

1. `idle` — mic ready, typed input available.
2. `requesting_permission` — browser permission prompt pending.
3. `listening` — visible timer and cancel button.
4. `uploading` — recording ended, sending to Daytona.
5. `transcribing` — Nosana request in progress.
6. `confirming` — transcript and editable action/filter chips visible.
7. `executing` — confirmed existing API/map action in progress.
8. `speaking` — response visible while device speech plays; stop control available.
9. `error` — actionable retry plus typed fallback.

Never show “listening” before microphone permission succeeds, and never show a fabricated transcript while waiting.

## Failure behavior

| Failure | Product behavior |
|---|---|
| Microphone denied/unavailable | Explain how to enable it; keep typed brief fully usable |
| Empty/silent recording | Ask the user to retry; do not call the map |
| Unsupported audio format | Explain supported browser path; retain transcript box for typing |
| Nosana deployment starting | Show “voice service warming up”; retry with bounded backoff |
| Nosana timeout/unavailable | Preserve recording only until request completes, then discard; invite typed input |
| `INSUFFICIENT_FUNDS` | Operator alert; UI falls back to text without exposing billing details |
| Transcript uncertain | Show transcript and ambiguity; require correction |
| Building ambiguous | Show canonical candidate list |
| No building match | Do not move the map; keep manual search |
| Amenity adapter failure | Say “unresolved,” not zero nearby |
| Speech synthesis failure | Display answer and remain usable |

## Security and privacy decisions

- Ask for microphone permission only after a user gesture.
- Display a recording indicator and a clear stop/cancel control.
- State: “Audio is sent to our Nosana speech service for transcription and discarded after processing.”
- Do not retain recordings by default.
- Do not include transcript/audio in analytics, logs, screenshots or sponsor proof.
- Treat transcript as untrusted user input; escape it before HTML insertion.
- Never execute arbitrary commands or accept coordinates/URLs from the transcript.
- Restrict returned commands to a closed schema and known action enum.
- Keep `NOSANA_API_KEY` server-side in Daytona secrets.
- Pin container image versions/digests and model revisions.
- Scan the image and review its license before deployment.
- Assume ordinary Nosana definitions/results may be public; use confidential jobs for secrets or sensitive definitions.

## Performance targets and measurements

Targets are product goals, not claims about Nosana:

- Recording stop to visible transcript: p50 under 3 seconds, p95 under 8 seconds after warm-up.
- Transcript confirmation to map movement: under 1 second for a cached building.
- Complete voice-to-map response: p50 under 6 seconds after warm-up.
- Availability during demo window: one successful health check immediately before each rehearsal/demo.

Record separately:

- browser audio duration and encoding time;
- Daytona upload/proxy time;
- Nosana endpoint time-to-first-byte and total inference time;
- intent parsing time;
- building resolution and amenity-query time;
- speech start delay.

The published Nosana Whisper example is a batch proof and reports roughly 118 seconds for its operation. Do not use that figure as an expected endpoint latency. Benchmark the selected warm service with our audio and chosen model.

## Sponsor proof checklist

Evidence must demonstrate a real request without exposing a credential or recording:

- Nosana deployment ID and dashboard link.
- Deployment status `RUNNING`.
- selected GPU market/model/container version.
- redacted job definition or deployment revision.
- `/health` response and timestamp.
- request ID, audio duration, response status and latency (no audio/transcript required in public artifact).
- Nosana worker/job/deployment identity returned by the platform where available.
- screen capture showing: mic -> listening -> real transcript -> editable confirmation -> God's Eye map movement -> sourced nearby results -> spoken/displayed explanation.
- failure capture showing text fallback when Nosana is unavailable.
- credit balance checked before demo and spending recorded after rehearsal.

Never claim “Nosana voice” based only on a decorative mic, browser transcription, a mocked response or a container that was never called.

## Implementation sequence

### Gate 0 — account and platform

- [ ] Log in at `deploy.nosana.com`.
- [ ] Create a short-lived API key named for the hackathon and set its expiry.
- [ ] Add credits and verify available balance.
- [ ] Save `NOSANA_API_KEY` as a Daytona secret, not a file.
- [ ] Inspect current market queue, availability, VRAM and price.

### Gate 1 — local service contract

- [ ] Select and license-review a maintained Whisper/faster-whisper server image.
- [ ] Pin the image and model revision.
- [ ] Test `/health` and transcription locally with synthetic/non-sensitive audio.
- [ ] Confirm accepted browser MIME types and JSON response format.
- [ ] Measure warm and cold latency.

### Gate 2 — real Nosana deployment

- [ ] Create job definition and run `validateJobDefinition`.
- [ ] Create deployment with one replica and chosen market.
- [ ] Start deployment and wait for `RUNNING` plus health check.
- [ ] Call endpoint with a test clip and save redacted proof.
- [ ] Configure timeout/extension and credit alert for the demo window.

### Gate 3 — Daytona adapter

- [ ] Implement `rental_buddy/adapters/nosana_voice.py`.
- [ ] Implement server-side audio validation, timeout and redacted telemetry.
- [ ] Add config fields without defaults that pretend Nosana is available.
- [ ] Return explicit `unavailable`, `timeout`, `invalid_audio` and `success` states.
- [ ] Add unit tests with mocked HTTP boundaries; never call paid Nosana in normal tests.

### Gate 4 — command and map flow

- [ ] Add/validate `contracts/voice-brief.schema.json`.
- [ ] Display transcript and editable chips before submission.
- [ ] Resolve canonical building and ambiguities.
- [ ] Reuse the existing typed recommendation/map request.
- [ ] Add amenity layer commands including the new fitness dataset.
- [ ] Generate response from structured evidence only.

### Gate 5 — UX, fallback and proof

- [ ] Implement all UI states and accessibility labels.
- [ ] Test microphone denial, silence, timeout, Nosana failure and speech failure.
- [ ] Test desktop and mobile.
- [ ] Run at least ten representative utterances with Singapore names/accents.
- [ ] Capture redacted Nosana and browser proof.
- [ ] Have the non-builder participant independently review sponsor evidence and spoken claims.

## Implementation status

Updated 29 August 2026 by participant-2 (Jasper), building on the prework above.

Gate 3 (Daytona adapter) and the server half of Gate 4 are built and tested.
Gates 0, 1 and 2 are account and deployment work that only a human can do, and
the console wiring for Gate 5 is still outstanding.

| Piece | State |
|---|---|
| `rental_buddy/adapters/nosana_voice.py` | Built. Multipart upload, health check, explicit `missing_endpoint` / `unsupported_audio_type` / `audio_too_large` / `audio_too_short` / `service_warming_up` / `timeout` / `empty_transcript` states |
| `rental_buddy/voice.py` | Built. Deterministic interpreter: spoken numbers, the five console parameters, building resolution against the packaged database, amenity layers, radius, ambiguities, `unread` |
| `contracts/voice-brief.schema.json` | Built. The proposed-command contract; `needs_confirmation` is a constant |
| `POST /api/voice/transcribe`, `POST /api/voice/interpret`, `GET /api/voice/health` | Built |
| `/api/config` → `voice_configured` | Built. The console uses it to decide whether the microphone may be offered |
| `tests/test_nosana_voice.py` | Built. 28 offline tests, every HTTP boundary mocked, no credits spent |
| `nosana/whisper-stt.job.json` | Drafted with a deliberate image placeholder — see `nosana/README.md` |
| Console microphone wiring | **Not built.** Deferred to avoid colliding with concurrent edits to `app/static/index.html` |
| Real Nosana deployment and sponsor proof | **Not done.** Requires an account, an API key, and credits |

### What has actually been proven

Against a local server implementing the same two routes a Whisper image
exposes, over a real socket:

- the multipart body is well formed (independently checked by the receiving
  server: boundary, file part, filename, model and language fields);
- "My budget is thirty-five hundred dollars, I need at least six hundred square
  feet near SGInnovate, under twenty minutes" produces exactly
  `monthly_budget 3500`, `minimum_sqft 600`, `workplace SGInnovate`,
  `maximum_commute_minutes 20`, with nothing left unread;
- "Go to Marina One Residences and show groceries and gyms within one
  kilometre" resolves to the canonical `MARINA ONE RESIDENCES`, layers
  `grocery` and `fitness`, radius 1000 m;
- "Show me The Sail at Marina Bay" reaches `THE SAIL @ MARINA BAY`;
- an unknown building returns zero matches and an ambiguity, so the map does
  not move;
- with no endpoint configured the transcribe route returns 503 with an
  unresolved transcription and no transcript.

No Nosana request has been made. Nothing here claims sponsor usage.

### The two parsers, and why there are two

`parseBrief()` in the console parses *typed* briefs client-side and is covered
by `artifacts/ui/brief-parse-cases.json`. `rental_buddy/voice.py` parses
*spoken* transcripts server-side, because dictation arrives as number words
("thirty-five hundred") that carry no digits, and because resolving a building
name needs the packaged database. They serve different inputs; neither is a
copy of the other. If they ever need to agree on a rule, change it server-side
and have the console call `/api/voice/interpret`.


## Representative acceptance utterances

1. “Go to Marina One Residences and show groceries and gyms within one kilometre.”
2. “Show me The Sail at Marina Bay and nearby MRT and restaurants.”
3. “My budget is thirty-five hundred dollars, I need at least six hundred square feet near SGInnovate, under twenty minutes.”
4. “Compare Reflections at Keppel Bay with Caribbean at Keppel Bay.”
5. “What do we actually know about the rent and commute for this building?”
6. An ambiguous building name that must show choices.
7. An unknown building that must not move the map.
8. A silent recording.
9. Microphone permission denied.
10. Nosana endpoint unavailable with successful typed fallback.

Evaluate exact transcript, interpreted fields, user correction path, resulting existing API request, map target, source-backed answer and latency.

## Open decisions before implementation

1. Which maintained faster-whisper server image and model size meet the latency/accuracy target on the selected market?
2. Does the selected endpoint support an application-level auth token without exposing it in a public job definition?
3. Which browser audio MIME types work consistently on the team's actual demo laptops/phones?
4. Do we need multilingual English/Mandarin handling for the demo, or English only?
5. Is browser speech synthesis acceptable for judging, or is a later Nosana TTS model strategically valuable?
6. What is the current Nosana credit balance and selected market cost during the judging window?

## Documentation reviewed

Primary Nosana pages reviewed for this guide:

- Support entry point: https://deploy.nosana.com/support/
- Current documentation home: https://learn.nosana.com/
- Getting started: https://learn.nosana.com/about/getting-started.html
- Deployments and lifecycle: https://learn.nosana.com/deployments/intro.html
- Deployment strategies: https://learn.nosana.com/deployments/strategies.html
- GPU markets: https://learn.nosana.com/deployments/gpu-markets.html
- Deployment options: https://learn.nosana.com/deployments/options.html
- Job execution flow: https://learn.nosana.com/deployments/jobs/job_execution_flow.html
- Job definition schema: https://learn.nosana.com/deployments/jobs/job-definition/schema.html
- Validation: https://learn.nosana.com/deployments/jobs/job-definition/validation.html
- Health checks: https://learn.nosana.com/deployments/jobs/job-definition/health-checks.html
- Services/multi-service networking: https://learn.nosana.com/deployments/jobs/job-definition/services.html
- Confidential jobs: https://learn.nosana.com/deployments/jobs/job-definition/confidential.html
- Endpoint tutorial: https://learn.nosana.com/inference/endpoints
- Whisper example: https://learn.nosana.com/inference/examples/whisper.html
- vLLM example: https://learn.nosana.com/inference/examples/vllm.html
- LMDeploy example: https://learn.nosana.com/inference/examples/lmdeploy.html
- API introduction and production base: https://learn.nosana.com/api/intro.html
- API-key setup: https://learn.nosana.com/api/get-api-key.html
- First API job: https://learn.nosana.com/api/first-job.html
- Create deployments: https://learn.nosana.com/api/create-deployments.html
- Manage deployments: https://learn.nosana.com/api/manage-deployments.html
- Markets API: https://learn.nosana.com/api/markets
- Credits API: https://learn.nosana.com/api/credits.html
- Wallet authentication: https://learn.nosana.com/api/wallet-authentication.html
- Vault management: https://learn.nosana.com/api/vault-management.html
- Interactive API reference: https://dashboard.k8s.prd.nos.ci/api/swagger

Pages about hosting GPUs, staking and low-level Solana programs were reviewed at the documentation-index level but are not implementation dependencies for Rental Buddy's API-key/credit deployment path. The team is consuming compute, not operating a GPU host or writing Nosana protocol programs.
