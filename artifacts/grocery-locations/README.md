# Singapore grocery location database

Map-ready grocery and food-shopping locations for Rental Buddy / God's Eye.

## Deliverables

- `singapore_grocery_locations.db`: integration database for map queries.
- `singapore_grocery_locations.csv`: spreadsheet-compatible review and exchange file.
- `grocery_overpass.query`: reproducible OpenStreetMap discovery query.

## Current coverage

| Category | Locations | With address | With postal code |
|---|---:|---:|---:|
| Supermarket | 752 | 721 | 721 |
| Convenience store or minimart | 1,183 | 1,057 | 1,039 |
| Marketplace | 103 | 73 | 72 |
| Greengrocer | 96 | 94 | 94 |
| **Total** | **2,134** | **1,945** | **1,926** |

There are 2,017 named locations. Confidence is high for 1,755, medium for 262,
and low for 117 unnamed locations. All coordinates fall inside the Singapore
query boundary and every populated postal code contains six digits.

The official 2025 Singapore count is 718 licensed supermarkets. This database
contains 752 supermarket candidates assembled from sources current through
2026, so it must not be interpreted as 752 confirmed SFA licences. New openings,
closures, shared premises, and source-definition differences explain why a map
candidate count can exceed the prior-year licence count. Filter on
`verification_tier`, `operational_status`, and `sfa_license_status` when the
distinction matters. The other categories are not comparable to the licensed-
supermarket count.

## Data model

The `grocery_locations` table contains a stable source ID, name, brand,
category, address, postal code, WGS84 latitude/longitude, opening hours, website,
phone, Google Place ID where available, source link, address source, confidence,
verification tier, operational state, SFA-licence verification state,
verification time, and reuse notes.

Jasper can plot individual stores using `latitude` and `longitude`, filter with
`subcategory`, and calculate proximity to rental buildings. Blank fields mean
unknown, not unavailable.

## Sources and reuse

Discovery data comes from OpenStreetMap and is subject to the ODbL 1.0 licence
and attribution requirements: https://www.openstreetmap.org/copyright

Major-chain and convenience-store reconciliation comes from the Health
Promotion Board's public participating-outlet directory, updated 23 July 2026:
https://help.hpb.gov.sg/ssp?id=kb_article_view_ssp&sysparm_article=KB0013641

An additional 78 supermarket candidates come from supermarket.sg and are marked
as secondary-directory records requiring a live check. Its structured pages
also supplied 465 reusable Google Place IDs across matched and added supermarket
rows; no restricted Google Places content was copied through the Google API.

Missing address fields were filled when possible from the OneMap-derived
Singapore address snapshot dated 2020-06-10. The nearest-building distance and
address source are retained so older or inferred rows can be reviewed.

The Singapore Food Agency's historical supermarket location download is no
longer available through its old dataset endpoint. The current official count
used as a completeness benchmark comes from Singapore's Licensed Food
Establishments annual series: 718 supermarkets at the end of 2025.

This database does **not** claim to contain every operating store. Small shops,
new openings, closures, and incompletely mapped businesses require periodic
refresh and live validation. Google Places content has not been copied into this
file; Google Place IDs may be added later under Google Maps Platform terms.
