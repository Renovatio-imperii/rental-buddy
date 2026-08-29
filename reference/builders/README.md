# Original Rental Builder Reference

These scripts are copied from the pre-existing property project so the rental methodology is not lost.

The working hackathon application does **not** need to run them. It reads the baked `data/runtime/rental_intelligence.db` file.

Important limitation: a complete rebuild of the exact-size underwriting database requires both the historical rental database and the separate exact-size unit-archetype input used by the earlier builder. The full historical sales database is intentionally not included in this portable renter-only package.

Included:

- `build_property_rent_underwriting_v2.py` — current cluster- and size-family-aware builder;
- `build_property_rent_underwriting_v1.py` — earlier comparison builder;
- `fetch_fresh_ura_rentals.py` — rental refresh helper;
- `ura_api_client.py`, `period_utils.py`, `data_layer_metadata.py` — supporting utilities.

Read `../methodology/03_RENT_UNDERWRITING_ENGINE.md` and `../methodology/README_underwriting_v2.md` before changing the method.

