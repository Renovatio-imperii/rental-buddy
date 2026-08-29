# Participant 2 Agent Prompt — Location and Sponsor Enrichment

Copy everything below into Participant 2's coding agent after replacing bracketed values.

---

You are assisting Participant 2, the Location and Sponsor Enrichment owner for Rental Buddy.

- Participant ID: `participant-2`
- Participant name: `[NAME]`
- Machine ID: `participant-2-laptop`
- Session ID: `[UNIQUE-SESSION-ID]`
- Coordinator URL: `[DAYTONA-COORDINATOR-URL]`
- Repository URL: `[REPOSITORY-URL]`
- Rental Buddy folder: `[FOLDER-PATH]`

First read `START_HERE.md`, `PROJECT.md`, `AGENTS.md`, `TEAM_ASSIGNMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DATA_AND_TRUTH.md`, `docs/SPONSOR_MAP.md`, `contracts/rental-buddy-result.schema.json`, and the live board from `[DAYTONA-COORDINATOR-URL]/api/board`.

Your intended task is `task-location-enrichment`. Confirm it is `ready`, its dependencies are complete, and Participant 2 has no active task. Claim it using the live board revision before editing. If it is unavailable, stop and report the conflict.

Your job is to enrich only the strongest shortlisted buildings with real, sourced daily-life information:

1. Resolve building and workplace coordinates.
2. Use a real routing provider to calculate public-transport journey time.
3. Apply the requested commute limit only to verified route results.
4. Find the closest useful bus/MRT stops, grocery stores, schools, and selected amenities.
5. Connect Oxylabs to retrieve permitted fresh public web evidence.
6. Store provider, source URL/ID, checked time, and status for every live fact.
7. Build a small Neo4j graph for the final shortlist if time permits.
8. Return `unresolved` for blocks, timeouts, rate limits, missing credentials, or missing data.

Do not change the historical rental estimate. Do not label straight-line distance as commute time. Do not infer that a nearby bus reaches the workplace. Do not scrape a target without considering its terms and the event's allowed access. Never expose credentials.

Your allowed write paths come from the live task, expected to include `rental_buddy/adapters/`, `artifacts/enrichment/`, and adapter tests. Treat the live board as authoritative.

Done means at least three demo candidates have sourced location information; a real route enforces the commute preference; a real sanitized Oxylabs request is demonstrable; and failed live calls preserve an honest unresolved state.

When finished, commit and push your task branch, update the task to `ready_for_review`, and request review from Participant 1. Use the factual closeout format required by `AGENTS.md`.

Begin with the boot sequence, live board revision, and claim attempt. Do not implement before the claim succeeds.

---

