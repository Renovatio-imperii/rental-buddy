# Start Here

## If you have five minutes

Rental Buddy helps a Singapore renter answer:

> Given my monthly budget, minimum space, workplace, and commute limit, which building and unit profiles are supported by recent signed-rent evidence and fit my daily life?

The portable baseline already works for the first half of that question. It can search 24,179 precomputed exact-size rent estimates across 2,393 projects and return evidence-backed candidates by budget, size, rent PSF, confidence, and recency.

Location, real transit time, nearby amenities, and active listing availability are separate enrichment lanes. They must never be invented or silently inferred.

## Read in this order

1. `PROJECT.md` — the user promise and scope.
2. `AGENTS.md` — rules for every human and AI assistant.
3. `docs/ARCHITECTURE.md` — how the pieces fit.
4. `docs/DATA_AND_TRUTH.md` — what each data field really means.
5. `contracts/rental-buddy-result.schema.json` — shared product output.
6. `harness/state/project.board.json` — current tasks and ownership.
7. Your claimed task packet and only the code relevant to it.

## Run the baseline

```bash
python3 -m unittest discover -s tests -v
python3 -m rental_buddy.cli stats
python3 -m rental_buddy.cli recommend \
  --budget 3500 \
  --min-sqft 600 \
  --workplace "SGInnovate" \
  --max-commute 20 \
  --limit 4
python3 -m rental_buddy.server --host 0.0.0.0 --port 8000
```

The web service exposes:

- `/` — renter interface;
- `/api/health` — data and coordinator health;
- `/api/recommendations` — Rental Buddy result JSON;
- `/api/board` — shared team board;
- `/api/board/claim`, `/update`, `/review`, `/integrate` — board transitions.

## Before parallel work begins

The team lead should:

1. Put this folder into one Daytona sandbox.
2. Create or choose the remote Git repository.
3. Run `scripts/configure_kickoff.py` with the participant names and shared URLs.
4. Start the service with `scripts/daytona_bootstrap.sh`.
5. Give every participant the coordinator URL, repository URL, participant ID, and `TEAM_AGENT_PROMPT.md`.
6. Have each participant claim one task before editing.

For the fastest role assignment, use `TEAM_ASSIGNMENTS.md` and give each participant the matching file under `prompts/`.

If there are only three people, remove `participant-4` or leave it offline. The team lead absorbs `task-demo-sponsor-story` while still limiting each person to one active build task at a time.

## The one sentence nobody should violate

Historical signed-rent evidence can support a fair-rent estimate; it does not prove a live unit is available or that a commute is within the requested time.
