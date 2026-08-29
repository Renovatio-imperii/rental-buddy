# Jasper handoff: Singapore education locations

This package contains 358 sourced map records: 337 MOE mainstream/pre-university schools and 21 polytechnic, ITE, university, or separately named university-campus records. 358 rows have OneMap coordinates; 0 remain explicitly unresolved.

## Files

- school_locations.csv — browser/map import.
- school_locations.db — SQLite table school_locations.
- unresolved_locations.csv — records Jasper must not plot until resolved.
- COVERAGE_REPORT.md — counts, QA, and truth boundary.
- sources.json — dataset and official source registry.
- onemap_geocode_cache.json — auditable OneMap response cache used by the build.

## Important fields

- location_id: stable map identifier.
- institution_category: primary_school, secondary_school, mixed_level_school, pre_university, polytechnic, ite_college, or university category.
- latitude / longitude: WGS84 coordinates only when location_status is verified.
- address_source_url and coordinate_source_url: provenance.
- checked_at and source_dataset_vintage: freshness.

## Safe SQLite query

    SELECT location_id, institution_name, institution_category,
           address, postal_code, latitude, longitude,
           address_source_url, coordinate_source_url, checked_at
      FROM school_locations
     WHERE location_status = 'verified';

Jasper should plot only verified rows, group marker styling by institution_category, and calculate distance from the selected rental coordinate at runtime. Any straight-line result must be labelled straight-line distance, not walking time. Do not use proximity as a claim about admission, catchment, ranking, or quality.
