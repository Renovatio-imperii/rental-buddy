# Renter Experience — Gate Evidence

Task: `task-renter-experience` · Builder: participant-2 (Jasper) · Captured 2026-08-29 (SGT) with headless Chrome against a locally running `rental_buddy.server`.

The interface was rebuilt as a **God's Eye** console: a dark tactical layout with a
contacts roster, a coordinate-accurate plot, and a per-candidate evidence dossier.
The earlier card-based build is preserved in git at commit `1634be0`.

## Gate `ui-demo` — rendered happy-path demo

- `godseye-nofix-desktop.png` — 1600px, live `/api/recommendations` for the demo brief
  (S$3,500 / 600 sqft / SGInnovate / 20 min). The packaged model has no coordinates, so
  the plot stays empty and states it: **"NO POSITION FIX — 4 CONTACTS UNPLOTTED"**. Every
  candidate is still listed in the roster, marked `NO FIX · NOT PLOTTED`.
- `godseye-enriched-desktop.png` — the same page rendering the **real** enrichment artifact
  `artifacts/enrichment/enrichment-20260829T034628Z.json` (replayed through a local harness
  because the Daytona sandbox has no outbound internet). Three candidates plot at their real
  geocoded positions; the fourth (CHANGI GREEN, never geocoded) stays off the plot.
- `godseye-enriched-mobile.png` — 430px viewport. Plot, roster, and dossier stack in one
  column with no horizontal overflow.

Earlier card-build captures (`happy-path-*.png`, `state-*.png`) are retained for history.

## Gate `ui-states` — loading, empty, and error states

Frozen via the `?qa_state=loading|empty|error` QA hook in `index.html`; the app itself never
sets it. The error message is explicitly labelled "Simulated failure for QA evidence."

- loading — skeleton shimmer rows in the contacts rail, `ACQUIRING…` on the plot.
- empty — no-match state with actionable suggestions.
- error — failure state with a retry button.

## Why the plot is not a "fake map"

`task-renter-experience` forbids a fake map, so every pixel of geography is sourced:

- **Positions.** A candidate is drawn only when `location.status === 'verified'` with finite
  coordinates from a named geocoder (`nominatim_openstreetmap` here). Anything else — missing,
  `not_enriched`, or `unresolved` — is listed as `NO FIX` and never placed. The HUD counts
  `POS FIX` and `NO FIX` separately so an unplotted candidate is visible, not hidden.
- **The workplace pin** is read back from the routing provider's own request URL, which encodes
  the coordinates it actually resolved. With no verified route there is no pin.
- **Projection.** Real Web Mercator, aspect-matched so it is never stretched, with a scale bar
  computed from real ground distance at the view's centre latitude.
- **Basemap.** Real OpenStreetMap raster tiles, attributed on screen as soon as one is drawn.
  A dark colour grade is applied to real imagery — no geography is invented. If tiles cannot be
  fetched the HUD reads `BASEMAP UNAVAILABLE` and the plot falls back to a bare graticule.
- **Commute connectors are not routes.** The routing call uses `overview=false` and returns a
  duration with no geometry, so the dashed line is drawn and labelled `LINK, NOT ROUTE`. It is
  coloured green inside the commute limit and amber over it.

## Truth-handling notes for the reviewer

- The recommendation score is labelled ("evidence score", tooltip: blend of evidence factors,
  not building quality).
- Every live fact renders provider + checked time; amenity distances carry "*straight-line
  distance, not travel time"; the commute layer notes "duration only, no route geometry returned".
- `unresolved` is rendered as its own state ("Not treated as a pass or a fail" / "A blocked check
  is not 'no listings'"), never as a negative.
- Availability is `not checked` for every candidate and renders as pending with "This profile is
  not a listing." It can only show verified if a real adapter supplies data.
- The "Load enrichment" file loader and the "Must have" preference popover were removed once the
  search criteria all became visible on screen; the console carries only those criteria now.

Reproduce: `python3 -m unittest discover -s tests` (17 checks, including the 9 in
`tests/test_ui_contract.py`) plus the commands in the task closeout.
