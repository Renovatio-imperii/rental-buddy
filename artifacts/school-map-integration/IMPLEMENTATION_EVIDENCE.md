# School map integration evidence

## Result

The committed Singapore education snapshot is now a first-class God's Eye
layer. Every rental recommendation is resolved through the existing project
location database and receives up to 30 nearest verified education locations
within 3 km.

The map plots every returned coordinate and labels the nearest five to keep the
scene readable. The dossier lists names, categories, addresses, postcodes, and
straight-line distance. It explicitly does not claim school quality, admission,
catchment, operational status, walking time, or travel time.

## Source

- Database: `artifacts/school-education-locations/school_locations.db`
- Verified dataset rows: 358
- Coordinate provider: OneMap Search
- Included categories: primary, secondary, mixed-level, pre-university,
  polytechnics, ITE colleges, autonomous universities, campuses, constituent
  colleges, and university institutes.

## Checks

- Before the concurrent voice merge, `python3 -m unittest discover -s tests -v`:
  135 tests passed.
- After rebasing onto the newest `main`, 167 tests passed, including every
  school, map, and interface check. Eight new `test_nosana_voice.FactGuardTests`
  error because the concurrent voice lane does not yet define
  `verify_proposal` or `merge_with_rules`; the school integration does not
  touch those owned voice files.
- `python3 -m compileall -q rental_buddy tests`: passed.
- Both inline browser scripts compile as JavaScript: passed.
- Local HTTP smoke test: `/api/health`, `/api/schools`, and `/` returned 200.
- Five real rental recommendations returned 17–30 nearby schools each from the
  358-row dataset.
- Example: `MELVILLE PARK` returned 30 schools with real categories, addresses,
  coordinates, and bounded distances.

## Review

Jasper approval was reported by the project owner before integration. The final
live deployment is still checked after merge so board status reflects the
running Daytona service rather than only a code review.
