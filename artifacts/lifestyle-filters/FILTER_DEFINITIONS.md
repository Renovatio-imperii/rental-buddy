# Lifestyle Filters — definitions, sources, and unknown-data rules

Task `task-lifestyle-filters` (T11) · builder participant-2 (Jasper) · 2026-08-29

## The rule that governs every filter

A preference is enforced **only against evidence that was actually retrieved**. Each
candidate gets one of three verdicts per filter:

| verdict | meaning |
|---|---|
| `pass` | the sourced evidence satisfies the preference |
| `fail` | the sourced evidence contradicts the preference |
| `unevaluable` | there is no evidence to judge it — the provider failed, the lane never ran, or the dataset lacks the field |

`unevaluable` is never collapsed into `fail`. A blocked Overpass call is not "no
supermarkets nearby"; a routing timeout is not "too far to commute". This is the
difference the `forbidden_outputs` on this task exist to prevent.

## Unknown-data policy — the renter chooses

| policy | behaviour |
|---|---|
| `keep` (default) | the candidate is retained and carries a warning naming exactly which filters had no evidence, worded as *"This is missing evidence, not a passing result."* |
| `exclude` | the candidate is removed, and the count is reported in `summary.lifestyle_filters.candidates_removed_unevaluable` |

Under both policies the counts of removed-failed and removed-unevaluable are
reported separately, so nothing disappears silently.

## The filters

| key | label | unit | source | measure |
|---|---|---|---|---|
| `grocery_within_m` | Supermarket nearby | metres (straight line) | OpenStreetMap via Overpass | straight-line distance to the nearest sourced supermarket or convenience shop |
| `mrt_within_m` | MRT nearby | metres (straight line) | OpenStreetMap via Overpass | straight-line distance to the nearest sourced MRT station |
| `bus_within_m` | Bus stop nearby | metres (straight line) | LTA DataMall BusStops registry, else OpenStreetMap | straight-line distance to the nearest sourced bus stop |
| `min_restaurants` | Food options nearby | count | the food discovery lane's provider | number of food places returned within the provider's own radius |
| `max_commute_minutes` | Commute limit | minutes | OneMap public transport, else OSRM | door-to-door duration from a verified route, in the mode actually used |
| `min_sqft` | Minimum floor area | square feet | packaged signed-rent underwriting | floor area of the unit profile |
| `bedrooms` | Bedrooms | count | packaged signed-rent underwriting | bedroom count of the unit profile |

**Distances are straight-line metres, never walking time.** That is what the amenity
providers return, and the unit string says so everywhere it is shown.

Definitions are served from `GET /api/lifestyle-filters` and travel with every
filtered result under `provenance.lifestyle_filter_definitions`, so the interface
never restates what a filter means.

## Where filters are applied

After enrichment, never inside the SQL screen — the evidence they judge (commute,
amenities, food) only exists once the enrichment lane has run.

- `GET /api/recommendations?grocery_within_m=500&unknown_policy=keep`
- `python3 -m rental_buddy.adapters.enrich --budget 3500 --min-sqft 600 --grocery-within-m 700 --max-commute-minutes 20`

## Evidence from real data

Against `artifacts/enrichment/enrichment-20260829T050657Z.json` (3 enriched
candidates plus 1 never enriched):

```
grocery<=700m + commute<=20min [keep]     kept 2   failed-out 2   unknown-out 0
  RIVERSAILS                grocery=pass  commute=pass
  CHANGI GREEN              grocery=unevaluable  commute=unevaluable   (kept, warned)
bus<=200m [keep]                          kept 4   failed-out 0   unknown-out 0
mrt<=1200m [exclude]                      kept 1   failed-out 2   unknown-out 1
  CHANGI COURT              mrt=pass  (Simei, 1060 m straight line)
```

Carissa Park (21.9 min) and Changi Court (20.7 min) fail the 20-minute commute on
verified OSRM routes — a real failure. Changi Green is unevaluable throughout
because its enrichment never ran, and is kept-and-warned or excluded by policy.

Through the un-enriched API every amenity filter is `unevaluable` ("amenity lane
not run for this candidate"), which is the honest answer: with `keep` all
candidates survive with warnings, with `exclude` none do.

## Interface

Preferences are chips above the console: add from a dropdown built from the API
definitions, edit the number inline, remove with ×. The `unknown_policy` selector
sits beside them. `setPreference(key, value)` is the single entry point, so the
planned voice layer adds preferences the same way typed input does — verified to
produce byte-identical request fields.

Each property's dossier shows a **Your preferences** block with one line per
filter: what was wanted, the verdict, and the explanation ("FairPrice 166 m away
in a straight line (limit 500 m)"), with unevaluable results labelled *no
evidence* rather than a failure.

## Tests

`tests/test_lifestyle.py` — 22 fixtures covering every filter, both policies, and
the provider-failure-vs-genuine-failure distinction. `tests/test_ui_contract.py`
adds chip and verdict checks. Full suite: 77 tests passing.

## Contract change

Additive only: `candidates[].filter_evaluation` (verdicts) and
`summary.lifestyle_filters` / `provenance.lifestyle_filter_definitions`. No
existing field changed meaning, and the request block is untouched. This is a
`shared_contract` task, so it needs independent review before integration.
