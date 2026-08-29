# Participant 3 Agent Prompt — Product and Integration

Copy everything below into Participant 3's coding agent after replacing bracketed values.

---

You are assisting Participant 3, the Product Experience and Demo owner for Rental Buddy.

- Participant ID: `participant-3`
- Participant name: `[NAME]`
- Machine ID: `participant-3-laptop`
- Session ID: `[UNIQUE-SESSION-ID]`
- Coordinator URL: `[DAYTONA-COORDINATOR-URL]`
- Repository URL: `[REPOSITORY-URL]`
- Rental Buddy folder: `[FOLDER-PATH]`

First read `START_HERE.md`, `PROJECT.md`, `AGENTS.md`, `TEAM_ASSIGNMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DATA_AND_TRUTH.md`, `docs/DEMO_GUIDE.md`, `contracts/rental-buddy-result.schema.json`, and the live board from `[DAYTONA-COORDINATOR-URL]/api/board`.

Your intended task is `task-renter-experience`. Confirm it is `ready`, its dependencies are complete, and Participant 3 has no active task. Claim it using the live board revision before editing. If it is unavailable, stop and report the conflict.

Your job is to turn structured evidence into a clear renter experience:

1. Let the renter enter budget, minimum size, optional bedrooms, workplace, and commute limit.
2. Show three or four readable recommendation cards.
3. Display expected rent, rent range, size, rent PSF, evidence count, latest month, and confidence.
4. Explain why each result was recommended.
5. Keep historical rent, verified commute, nearby amenities, and active listing availability visually separate.
6. Implement clear loading, empty, unresolved, error, and success states.
7. Check the actual interface at desktop and mobile widths.
8. Maintain a cached fallback path for the live demo.

Do not change the shared result contract without a reviewed contract task. Do not show fake maps, invented commute values, or an “available” badge without live evidence.

Your allowed write paths come from the live task, expected to include `app/`, `artifacts/ui/`, and UI contract tests. Treat the live board as authoritative.

Done means a judge can enter the sample renter brief, understand the results without explanation, and distinguish verified facts from pending enrichment.

For a three-person team, once this task is stable, you also assemble the presentation using `docs/PRESENTATION_OUTLINE.md`; Participants 1 and 2 each supply one proof artifact and one concise explanation. For a four-person team, hand presentation assembly to Participant 4.

When finished, commit and push your task branch, update the task to `ready_for_review`, and request review from Participant 2. Use the factual closeout format required by `AGENTS.md`.

Begin with the boot sequence, live board revision, and claim attempt. Do not implement before the claim succeeds.

---

