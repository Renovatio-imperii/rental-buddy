# Singapore fitness and wellness location data

The map-ready deliverables are:

- `artifacts/fitness-locations/singapore_fitness_locations.csv`
- `artifacts/fitness-locations/singapore_indoor_fitness_and_studios.csv` (420 rows; outdoor stations removed)
- `artifacts/fitness-locations/singapore_fitness_locations.db`

Every row in both files has a non-empty street address, a six-digit Singapore postal code, latitude, and longitude. Rows that could not meet that rule are kept out of the map file and recorded in `unresolved_fitness_locations.csv` with an explicit reason.

## Coverage

The current build contains 1,431 address-complete places. Of these, 420 are indoor gyms, studios, martial-arts venues, functional-training studios, or public sport-centre candidates. The remaining 1,011 are outdoor fitness stations and are explicitly categorized as such so they are never presented as commercial studios.

Indoor/studio coverage includes gyms, yoga, Pilates, barre, spin/cycling, boxing and kickboxing, martial arts, functional training, dance-fitness candidates, and SportSG public sport centres. The commercial supplement specifically cross-checks current published branches for Yoga Movement, Jal Yoga, The Pilates Works, Fitness First, F45, and BFT.

## Source and quality model

- OpenStreetMap supplies broad community-map coverage and coordinates.
- Sport Singapore via OneMap supplies public sport-centre candidates.
- OneMap Search supplies government address-index candidates.
- Official operator location pages and the current fit.sg directory supply commercial branch cross-checks; coordinates are matched to the OneMap-derived address index by postal code.

`verification_tier` and `operational_status` must be shown or respected by downstream code. A valid address means a record can be mapped; it does not guarantee the business is currently open. Commercial and community-map rows retain `needs_live_check` status for that reason.

The 2020 OneMap-derived address snapshot is used only for coordinate/address matching. Address provenance and nearest-address distance are retained per row. No Google Maps place content is copied into this dataset.

The commercial supplement contains 68 published branches, and all 68 have exact-postal coordinate matches from the address snapshot or the current OneMap fetch. Across all sources, 335 unresolved records are isolated in the unresolved file. A previous false value, postal code `000000`, is explicitly rejected by both the builder and automated tests.

## Jasper integration

Use `latitude` and `longitude` for markers and distance calculations, `category` for filters/icons, and `location_id` as the stable key. For commercial-only views, exclude `outdoor_fitness_station`. For higher-confidence public facilities, filter on `verification_tier = 'government_facility_candidate'`.

SQLite table: `fitness_locations`. Indexed columns: coordinates, category, and postal code.

## Rebuild

Run `rental_buddy/location_data/build_fitness_database.py` with the OSM, SportSG, address snapshot, OneMap commercial candidates, and commercial supplement inputs. The OneMap token is read only by `fetch_onemap_fitness.py` from `ONEMAP_TOKEN`; it is never written to the repository.
