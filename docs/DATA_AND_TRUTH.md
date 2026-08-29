# Data and Truth Boundaries

## Packaged runtime data

`data/runtime/rental_intelligence.db`

- Built 27 August 2026.
- 24,179 precomputed unit-profile rent estimates.
- 2,393 normalized projects.
- Latest signed-rent evidence month: July 2026.
- Main table: `project_unit_rent_estimates`.

Important fields:

- `exact_area_sqft` — exact-size archetype identified during precomputation;
- `bedrooms` — bedroom scenario supported or inferred from rental evidence;
- `conservative_rent`, `base_rent`, `optimistic_rent` — historical fair-rent range;
- `rent_confidence_score`, `rent_confidence_grade` — evidence confidence, not building quality;
- `evidence_count`, `latest_lease_date` — support and recency;
- `warning_flags`, `manual_check_required` — uncertainty that must remain visible.

`data/source/ura_rentals_history.db.gz`

- Compressed comprehensive historical rental database.
- Approximately 494,778 rental rows across roughly 3,220 project labels before packaging.
- Kept for evidence, audit, and future rebuild work.
- Not required for the fast hackathon search path.

`data/runtime/building_profiles_seed.db`

- Seeded registry of 2,015 buildings.
- Only five profiles were fully geocoded and core-QA-passed before packaging.
- Do not treat its missing fields as negative facts.
- Do not claim it already provides complete transport, school, or amenity coverage.

## Why exact size is possible

The source rental records contain a size band rather than an exact floor area. The earlier underwriting builder used known exact-size unit archetypes to distribute rent evidence inside the band and flag uncertain layout jumps.

Rental Buddy carries the baked renter-facing result. It does not expose purchase or investment calculations.

## User-facing language

Safe:

> Historical signed-rent evidence supports an expected monthly rent of approximately S$3,200 for this unit profile.

Unsafe:

> This apartment is available for S$3,200 now.

Safe:

> Commute has not yet been checked.

Unsafe:

> The building is within 20 minutes because a bus stop is nearby.

## Provenance disclosure

The accurate hackathon description is:

> Rental Buddy uses a pre-existing historical Singapore rental dataset refreshed before the event. The hackathon work builds the renter experience, live enrichment, sponsor integrations, multi-person harness, and Daytona deployment.

If event rules require a more detailed declaration, follow them.

