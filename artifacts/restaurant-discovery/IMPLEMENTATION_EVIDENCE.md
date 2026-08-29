# Restaurant discovery implementation evidence

Date: 2026-08-29  
Builder: Bryce (`participant-1`, `bryce-computer-2`)  
Task: `task-restaurant-discovery`

## Implemented

- On-demand discovery for any rental search candidate with a verified project coordinate.
- Foursquare Places as the rating-ranked provider when a server-side key is configured.
- OpenStreetMap Overpass as a credential-free fallback, with two documented public instances and an explicit straight-line-distance rather than quality ranking.
- A bounded SQLite cache with fresh, refreshed, stale-fallback, miss, and unresolved states.
- A countrywide Singapore OSM snapshot (8,356 named food places) as the final fallback when Daytona egress blocks live place providers; apartments are still resolved dynamically and are never preselected.
- A `/api/restaurants` endpoint that keeps provider credentials on the server.
- Up to 30 restaurant pins and a sourced dossier list for the apartment currently tracked on the God's Eye map.
- Sequential hydration of all candidates returned by a search; no demo-building preload is required.

## Checks run

- Full unit and contract suite: 63 tests passed.
- JavaScript syntax check: passed.
- Live OpenStreetMap provider check:
  - Carissa Park Condominium: 26 named food places within 1.5 km.
  - Changi Court: 30 named food places within 1.5 km.
- Browser QA:
  - Search produced four arbitrary candidates with verified address fixes.
  - Switching from RB-01 to RB-02 changed the focused map and dossier to 30 sourced restaurant pins.
  - OpenStreetMap attribution, cache state, straight-line-distance warning, and non-quality-ranking warning were visible.
  - No browser console warnings or errors.
  - Responsive check at 390 px had no horizontal overflow; map, contact roster, and dossier remained in the page flow.

## Cesium mainline port

- Merged the current Cesium/3D mainline into the feature branch instead of overwriting it with the earlier canvas interface.
- Wired the restaurant API's canonical `items` array into the existing Cesium Food amenity layer while retaining `places` compatibility for older enrichment artifacts.
- Verified `FOOD 26` becomes available for Carissa Park, toggles off and on, and renders sourced coordinate points without affecting transit, MRT, shop, or school controls.
- Limited restaurant labels to the nearest five while keeping every sourced point visible, avoiding 20–30 overlapping labels.
- Confirmed the sourced restaurant dossier, proximity-ranking caveat, cache provenance, mobile layout, and zero browser console errors on the Cesium build.

## Truth and failure behavior

- A missing project coordinate returns `project_location_unresolved`; no provider request is made.
- A places-provider failure remains unresolved unless a prior verified cache entry is available, in which case it is visibly marked stale.
- OpenStreetMap results never receive invented ratings, review counts, or quality labels.
- Only restaurants with real provider coordinates are plotted.
