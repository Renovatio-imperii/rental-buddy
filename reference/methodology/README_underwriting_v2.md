# Property Rent Underwriting V2

Created: 2026-06-06

## Current V2 Database

Use:

`property_rent_underwriting_v2.db`

This database was built from:

- `../current_rental_database/ura_rentals_current_comprehensive.db`
- `../current_sales_database/ura_sales_current_comprehensive.db`

V1 remains available as:

`property_rent_underwriting_current.db`

## What Changed From V1

V2 still creates a rent estimate for every project + exact sale size + bedroom scenario it can build from URA rental and sales data.

The main improvements are:

- cluster-aware rent selection
- tighter high/low outlier handling
- size/layout families inside each URA rental band
- possible layout jump flags
- less mechanical rent spreading across exact sizes

This is designed for cases like Queens Peak, where 431 sqft and 441 sqft 1-bed units likely rent similarly, while 484/495 sqft units may represent a different layout family because of a study area.

## V2 Counts

- Rental bands: 14,723
- Unit archetypes: 20,702
- Rent estimate rows: 23,665
- Manual-check rows: 9,342

## Key Tables

- `project_rental_bands`: rental evidence summarized by project, bedroom count, and URA rental size band.
- `project_unit_archetypes`: unique project/unit-size archetypes identified from URA sales data.
- `project_unit_rent_estimates`: conservative/base/optimistic rents, confidence scores, size-family fields, and manual-check flags.
- `rent_estimate_evidence`: rental rows used as evidence for each estimate.
- `rent_estimate_run_log`: build summary.

## New V2 Fields

Important new fields in `project_unit_rent_estimates`:

- `size_family_label`
- `size_family_index`
- `size_family_count`
- `layout_jump_flag`
- `rent_cluster_label`
- `base_cluster_count`
- `base_cluster_median`

## Audit Files

- `v2_confidence_distribution.csv`
- `v2_bedroom_inference_summary.csv`
- `v2_layout_jump_summary.csv`
- `v2_method_summary.csv`
- `v2_warning_flag_summary.csv`
- `v2_queens_peak_estimates.csv`
- `v1_vs_v2_queens_peak_comparison.csv`

## Queens Peak Result

For Queens Peak 1-bedroom units in the 40-50 sqm rental band:

- 40 sqm / about 431 sqft: base rent moved from about $3,532 in V1 to $3,800 in V2.
- 41 sqm / about 441 sqft: base rent moved from about $3,640 in V1 to $3,800 in V2.
- 45 sqm / about 484 sqft: base rent moved from about $3,792 in V1 to about $3,849 in V2.
- 46 sqm / about 495 sqft: base rent moved from about $4,247 in V1 to about $3,849 in V2, with optimistic rent about $3,940.

V2 treats 40/41 sqm as one size family and 45/46 sqm as another size family. It flags a possible layout jump and wide rent spread, so the report/screener should still show that the rent needs market verification.

## Important Interpretation

V2 does not know floorplans or study areas directly. It infers possible layout changes from exact-size gaps and rent clusters.

So V2 can say:

`possible layout jump`

It cannot prove:

`this unit has a study`

That still needs manual floorplan or agent verification.

