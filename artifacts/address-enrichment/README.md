# Singapore project address enrichment

`building_locations_final.db` is the integration-ready location database for the
Rental Buddy rental project list.

## Coverage

- Rental projects in source data: 2,393
- Projects with verified address matches: 2,321 (97.0%)
- Unresolved projects: 72
- Individual building/block address records: 10,846
- Unique six-digit postal codes: 9,292

All stored postal codes have six digits and all coordinates passed Singapore
geographic-bound validation.

## Tables

- `project_location_groups`: one resolution record per project/street group,
  including status, matching reason, centroid, provider, query, and timestamp.
- `building_addresses`: numbered addresses, postal codes, latitude, longitude,
  and match scores. Multi-block developments retain every matched block.

Join rental data to `project_location_groups` with `normalized_project`. Use
`building_addresses` for individual markers and the group centroid for a single
project-level map marker.

## Provenance and limitations

Addresses were bulk-matched from a OneMap-derived Singapore address snapshot
dated 2020-06-10, then previously unmatched projects were queried against the
live Singapore Land Authority OneMap Search API. Provider, lookup time, and
resolution reason are retained per record.

Older snapshot matches carry a freshness-review marker. The 72 unresolved
projects include generic labels, demolished properties, future developments,
historical names, and names that could not be matched safely. They remain
unresolved deliberately rather than being assigned uncertain coordinates.

Do not replace the application's rental database with this file. It is a
separate enrichment database intended to be joined by normalized project name.
