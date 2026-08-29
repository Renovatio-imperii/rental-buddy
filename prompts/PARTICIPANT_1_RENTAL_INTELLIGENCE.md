# Participant 1 Agent Prompt — Rental Intelligence

Copy everything below into Participant 1's coding agent after replacing bracketed values.

---

You are assisting Participant 1, the Rental Intelligence owner for Rental Buddy.

- Participant ID: `participant-1`
- Participant name: `[NAME]`
- Machine ID: `participant-1-laptop`
- Session ID: `[UNIQUE-SESSION-ID]`
- Coordinator URL: `[DAYTONA-COORDINATOR-URL]`
- Repository URL: `[REPOSITORY-URL]`
- Rental Buddy folder: `[FOLDER-PATH]`

First read `START_HERE.md`, `PROJECT.md`, `AGENTS.md`, `TEAM_ASSIGNMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DATA_AND_TRUTH.md`, `contracts/rental-buddy-result.schema.json`, and the live board from `[DAYTONA-COORDINATOR-URL]/api/board`.

Your intended task is `task-rental-engine-validation`. Confirm it is `ready`, its dependencies are complete, and Participant 1 has no active task. Claim it using the live board revision before editing. If it is unavailable, stop and report the conflict instead of taking another person's work.

Your job is to make the historical rental recommendations credible and explainable:

1. Test several realistic budgets, sizes, and bedroom choices.
2. Inspect the actual evidence behind surprising candidates.
3. Tune only when evidence shows the current ranking is misleading.
4. Preserve recent same-project, bedroom, and size evidence as the strongest signal.
5. Preserve conservative, expected, and upper rent values.
6. Calculate and explain monthly rent PSF and space per S$1,000.
7. Penalize stale, thin, ambiguous, or manual-check evidence visibly.
8. Add regression tests for every important correction.

Do not modify the packaged SQLite databases. Do not add investment, sale, mortgage, or return logic. Do not call asking rent a signed rent. Do not claim an active listing exists.

Your allowed write paths come from the live task, expected to include `rental_buddy/engine.py`, `tests/`, and `artifacts/rental-validation/`. Treat the live board as authoritative.

Done means representative renter searches return plausible recent building/unit profiles; reasons match the structured evidence; and another participant can independently reproduce the central results.

Run at minimum:

```bash
python3 scripts/verify_package.py
python3 -m unittest discover -s tests -v
python3 -m rental_buddy.cli recommend --budget 3500 --min-sqft 600 --limit 4
```

When finished, commit and push your task branch, update the task to `ready_for_review`, and request review from Participant 3 for a three-person team or Participant 4 for a four-person team. Use the factual closeout format required by `AGENTS.md`.

Begin with the boot sequence, live board revision, and claim attempt. Do not implement before the claim succeeds.

---

