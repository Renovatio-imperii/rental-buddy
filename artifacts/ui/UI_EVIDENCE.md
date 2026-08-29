# Renter Experience — Gate Evidence

Task: `task-renter-experience` · Builder: participant-2 (Jasper) · Captured 2026-08-29 (SGT) with headless Chrome against a locally running `rental_buddy.server`.

## Gate `ui-demo` — rendered happy-path demo

- `happy-path-desktop.png` — 1280px, live `/api/recommendations` for the demo brief (S$3,500 / 600 sqft / SGInnovate / 20 min). All four truth layers per card; commute/nearby/availability honestly pending (server-side search is historical-only).
- `happy-path-enriched-desktop.png` — the same page rendering the **real** enrichment artifact `artifacts/enrichment/enrichment-20260829T034628Z.json` (replayed through a local harness because the Daytona sandbox has no outbound internet). Shows verified OSRM driving commutes with over-limit warnings, verified Overpass amenities with straight-line labelling, availability still `not checked`.
- `happy-path-mobile.png` — 500px viewport (headless Chrome clamps windows to a 500px minimum; this still exercises the ≤560px breakpoint). Single-column form and cards, no horizontal overflow.

## Gate `ui-states` — loading, empty, and error states

- `state-loading.png` — skeleton shimmer cards while a search is in flight.
- `state-empty.png` — no-match state with actionable suggestions.
- `state-error.png` — failure state with a retry button.

States were frozen via the `?qa_state=loading|empty|error` QA hook in `index.html`; the app itself never sets it. The error message shown is explicitly labelled "Simulated failure for QA evidence."

## Truth-handling notes for the reviewer

- The recommendation score badge is labelled ("evidence score", tooltip: blend of evidence factors, not building quality).
- Every live fact renders provider + checked time; amenity distances carry "*straight-line distance, not travel time".
- `unresolved` is rendered as its own state ("Not treated as a pass or a fail" / "A blocked check is not 'no listings'"), never as a negative.
- No map is rendered anywhere; availability can only show as verified if a future adapter supplies real data.
- "Load result JSON" renders a CLI enrichment artifact client-side; it validates `schema_version` and reuses the same rendering path as the API.

Reproduce: `tests/test_ui_contract.py` (9 offline checks) plus the commands in the task closeout.
