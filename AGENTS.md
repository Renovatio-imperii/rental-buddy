# Instructions for Every Rental Buddy Agent

These rules apply to any AI assistant, coding agent, model, or automation working in this folder.

## Boot sequence

Before changing anything:

1. Read `START_HERE.md`, `PROJECT.md`, this file, `docs/ARCHITECTURE.md`, `docs/DATA_AND_TRUTH.md`, and `harness/state/project.board.json`.
2. State the accountable participant ID, participant name, machine/session ID, model/tool, and capabilities.
3. Fetch the latest board revision from the Daytona coordinator.
4. Confirm the participant has no other active task.
5. Claim one eligible task through the coordinator.
6. Read that task's scope, write paths, acceptance criteria, forbidden outputs, gates, and dependencies.
7. Do not edit until the claim succeeds.

The participant is accountable. An AI window is a temporary tool and cannot act as an independent peer reviewer for the same participant.

## Source-truth rules

1. `data/runtime/rental_intelligence.db` is the packaged runtime source for historical rental estimates.
2. Its estimates were precomputed from historical signed rental evidence and exact-size unit archetypes.
3. Asking rent is not signed rent.
4. A historical unit profile is not a live listing.
5. A web request failure, block, timeout, or rate limit is unresolved—not “no listing.”
6. Straight-line distance is not commute time.
7. A nearby bus stop does not prove a journey reaches the workplace within the limit.
8. Preserve provider, source URL or identifier, checked time, and unresolved state for every live fact.
9. Never invent buildings, rents, routes, amenities, schools, listings, source links, sponsor calls, tests, or screenshots.
10. Keep historical rent, live availability, commute, and amenities in separate fields.

## Work rules

1. One active task per participant.
2. Stay inside the task's declared write paths.
3. Treat `contracts/rental-buddy-result.schema.json` as shared. A contract change needs a reviewed task.
4. Do not modify the packaged database files during normal product work.
5. Never manually overwrite `harness/state/project.board.json` while the coordinator is running; use its API.
6. Never commit credentials or put them in prompts, logs, screenshots, JSON state, or artifacts.
7. Use Daytona isolation for untrusted code, scraping, browser workers, or sponsor SDK experiments.
8. A builder does not approve their own material work. Another participant must review it.
9. Record failed and unresolved checks honestly.
10. Preserve a cached fallback response before changing any live demo lane.

## Required closeout

Every build handoff must report:

```text
Participant:
Task:
Result commit or artifact:
Files changed:
Checks actually run:
Result:
Remaining risks or blockers:
Requested reviewer:
```

Review returns exactly `PASS`, `BLOCK`, or `NEEDS_HUMAN`. A passing task is not demo truth until the accepted commit is integrated and the integration checks run.

## High-value commands

```bash
python3 -m unittest discover -s tests -v
python3 -m rental_buddy.cli stats
python3 -m rental_buddy.cli recommend --budget 3500 --min-sqft 600 --limit 4
python3 -m rental_buddy.server --host 0.0.0.0 --port 8000
```

