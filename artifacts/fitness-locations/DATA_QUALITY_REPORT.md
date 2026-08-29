# Fitness location data-quality report

Checked: 2026-08-29 (Singapore)

## Dataset and intended grain

The deliverable represents one map marker per fitness or wellness location. `location_id` is the primary key. The main CSV and SQLite table are intended for Rental Buddy proximity searches and God's Eye map markers.

## Results

| Check | Result |
|---|---:|
| Deliverable rows | 1,431 |
| Indoor/studio/public-centre rows | 420 |
| Outdoor fitness stations | 1,011 |
| Missing required fields | 0 |
| Invalid or `000000` postal codes | 0 |
| Coordinates outside Singapore bounds | 0 |
| Duplicate `location_id` values | 0 |
| Unknown categories | 0 |
| Records isolated as unresolved | 335 |

Automated unit checks pass for classification, known false positives, and address/postal/coordinate completeness.

## Fitness categories

| Category | Rows |
|---|---:|
| Gym / fitness centre | 231 |
| Functional training | 53 |
| Yoga studio | 38 |
| Martial arts studio | 31 |
| SportSG public sport-centre candidate | 22 |
| Dance-fitness candidate | 17 |
| Pilates studio | 13 |
| Boxing / kickboxing studio | 8 |
| Spin / cycling studio | 6 |
| Barre studio | 1 |
| Outdoor fitness station | 1,011 |

## Risk and interpretation

Address completeness is safe for mapping: every retained row has a street address, valid six-digit postal code, and coordinates. The remaining medium risk is operational freshness. Community-map and directory rows may describe a business that has moved or closed, so their `operational_status` remains `needs_live_check`. This does not prevent map rendering, but the product should avoid claiming that every commercial venue is currently open until a later live verification pass.

The 335 unresolved records are excluded because missing or invalid location fields would create bad markers. This is intentional coverage loss, not silent imputation. Commercial directory branches that have a published address but could not be matched to coordinates are also not promoted into the main file.

## Automated safeguards

`tests/test_fitness_locations.py` rejects blank required fields, malformed postal codes, postal code `000000`, missing coordinates, and known classification false positives. The build retains source, verification tier, operational status, and address provenance for downstream filtering.
