# Nosana speech deployment

`whisper-stt.job.json` deploys one GPU container that serves a
Whisper-compatible HTTP API. Rental Buddy talks to it through
`rental_buddy/adapters/nosana_voice.py`.

## The image placeholder is deliberate

`REPLACE_WITH_PINNED_STT_IMAGE` is not an oversight. Nosana documents the job
schema but does not prescribe an image for this project, and shipping an
unverified `latest` tag would mean claiming a deployment we never tested. Before
the demo, pick one maintained faster-whisper server image, check its licence,
run it locally once, and pin it by digest:

```bash
docker run --rm -p 8000:8000 <candidate-image>
curl localhost:8000/health
curl -F file=@sample.webm -F model=Systran/faster-whisper-small \
     localhost:8000/v1/audio/transcriptions
```

The adapter expects exactly those two routes: `GET /health` and
`POST /v1/audio/transcriptions` returning `{"text": "..."}`. Any image meeting
that contract works without a code change. If the one you pick differs, change
`TRANSCRIBE_PATH` and `HEALTH_PATH` in the adapter rather than reshaping the
service.

## Deploy

```bash
npm i -g @nosana/cli          # or use the dashboard at deploy.nosana.com
nosana market list            # choose on price, queue, and VRAM at deploy time
nosana job post --file nosana/whisper-stt.job.json --market <ADDRESS> --timeout 90
```

Validate the definition with `validateJobDefinition` from `@nosana/kit` before
posting; it rejects unknown fields and duplicate operation IDs before credits
are spent. Deployments start as `DRAFT` and must be started explicitly.

## Wire it to Rental Buddy

The exposed port becomes an HTTPS service endpoint. Put it in `.env`:

```
NOSANA_STT_ENDPOINT=https://<the endpoint Nosana gives you>
NOSANA_DEPLOYMENT_ID=<deployment id, for sponsor proof>
NOSANA_STT_MODEL=Systran/faster-whisper-small
NOSANA_STT_TIMEOUT_SECONDS=20
```

Then confirm the service before relying on it:

```bash
curl localhost:8000/api/voice/health
```

`verified` means the deployment answered a health check. Anything else keeps the
microphone switched off in the console, which is the intended behaviour: the
control is never offered while it would fail.

`NOSANA_API_KEY` administers deployments through the Nosana API. It is not sent
to the speech endpoint and must stay server-side. If your deployment puts its
own token in front of the port, that separate value goes in `NOSANA_STT_TOKEN`.

## Testing without spending credits

`tests/test_nosana_voice.py` mocks every HTTP boundary and never calls Nosana.
For a socket-level check, point the endpoint at any local server implementing
the two routes above and exercise `POST /api/voice/transcribe`.
