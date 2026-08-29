# Data Foundation

## Source of truth

URA rental data is the rent source of truth. URA sales data is the purchase and exact-size source of truth.

Important limitation:

- Rental data includes bedroom count, project, rent, month, and size band.
- Sales data includes project, transaction price, exact floor area, date, and other sale details.
- Sales data does not include bedroom count.

This creates the central modeling problem:

Rental data knows bedrooms but only a size band. Sales data knows exact size but not bedrooms.

## Current rebuilt rental database

Current comprehensive rental DB:

`/Users/propertyagent/Documents/Codex/2026-06-03/SGprop-invest-platform/outputs/current_rental_database/ura_rentals_current_comprehensive.db`

It combines:

- Fresh URA API rental pull.
- Additional old local records that were missing from the fresh pull.

Counts:

- Fresh API rows: 450,119.
- Old DB extra rows: 17,672.
- Comprehensive total: 467,791.

Key note:

The missing Queens Peak March 2026 rental records that caused concern were found in the fresh pull.

## Current rebuilt sales database

Current comprehensive sales DB:

`/Users/propertyagent/Documents/Codex/2026-06-03/SGprop-invest-platform/outputs/current_sales_database/ura_sales_current_comprehensive.db`

It combines:

- Fresh URA API sales pull.
- Additional old local records that were missing from the fresh pull.

Counts:

- Fresh API rows: 137,897.
- Old DB extra rows: 8,916.
- Comprehensive total: 146,813.

Latest sales month confirmed:

- May 2026 data exists.
- No old May 2026 rows were missing.

## Current underwriting database

Current V1 rent underwriting DB:

`/Users/propertyagent/Documents/Codex/2026-06-03/SGprop-invest-platform/outputs/current_underwriting_database/property_rent_underwriting_current.db`

Current V2 rent underwriting DB:

`/Users/propertyagent/Documents/Codex/2026-06-03/SGprop-invest-platform/outputs/current_underwriting_database/property_rent_underwriting_v2.db`

V1 counts:

- Rental bands: 14,723.
- Unit archetypes: 20,702.
- Rent estimate rows: 23,665.
- Evidence rows: 73,463.
- Manual-check rows: 9,342.

Confidence distribution:

- A+: 365.
- A: 3,724.
- A-: 4,509.
- B+: 2,867.
- B: 4,640.
- B-: 1,651.
- C+: 1,810.
- C: 287.
- D: 97.
- Manual Check: 3,715.

V2 counts:

- Rental bands: 14,723.
- Unit archetypes: 20,702.
- Rent estimate rows: 23,665.
- Manual-check rows: 9,342.

V2 improvements:

- cluster-aware rent selection.
- tighter outlier handling.
- size/layout families within rental bands.
- possible layout jump flags.
- less mechanical exact-size spreading than V1.

## Current sales underwriting database

Current Sales Underwriting V1 DB:

`/Users/propertyagent/Documents/Codex/2026-06-03/SGprop-invest-platform/outputs/current_sales_underwriting_database/property_sales_underwriting_v1.db`

Purpose:

- fair purchase-price estimates by project, exact size, and floor range.
- sales outlier removal.
- bulk/en bloc/landed abnormal sale exclusion.
- sale confidence scoring.

Counts:

- Normal unit sales loaded: 131,733.
- Excluded sales loaded: 15,080.
- Price estimates created: 36,330.
- Distinct projects with estimates: 2,363.
- Sale evidence rows: 100,353.

Known validation:

- One-North Residences 103 sqm / about 1,109 sqft sale at $1.26M is now excluded as a sale-price outlier.
- Fair screening/support price for 103 sqm low-floor One-North is about $1.872M.

## Data organization rule

Keep current files clearly separated from archived pulls.

Current rental data:

- `outputs/current_rental_database/`

Archived rental pulls:

- `outputs/archive_rental_pulls/`

Current sales data:

- `outputs/current_sales_database/`

Archived sales pulls:

- `outputs/archive_sales_pulls/`

Current underwriting data:

- `outputs/current_underwriting_database/`

Current sales underwriting data:

- `outputs/current_sales_underwriting_database/`

## Do not overwrite

Do not append to or alter:

`/Users/propertyagent/ura-data/data/ura.db`

That is the old tool database. It can be used for comparison, but the rebuilt work should stay separate unless the user explicitly approves migration.
