import csv
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "rental_buddy/location_data/build_fitness_database.py"
SPEC = importlib.util.spec_from_file_location("fitness_builder", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FitnessLocationTests(unittest.TestCase):
    def test_commercial_categories(self):
        cases = {
            "Yoga Movement East Coast": "yoga_studio",
            "The Pilates Works Jurong": "pilates_studio",
            "BFT Outram": "functional_training",
            "F45 Training Novena": "functional_training",
            "Fitness First Bugis Junction": "gym_fitness_centre",
            "Bravery Taekwondo": "martial_arts_studio",
        }
        for name, expected in cases.items():
            self.assertEqual(MODULE.commercial_category(name), expected)

    def test_false_positive_names_are_not_studios(self):
        self.assertIsNone(MODULE.commercial_category("Barry Callebaut Chocolate Factory"))
        self.assertIsNone(MODULE.commercial_category("Gymkhana Avenue Pump Sump"))

    def test_deliverable_is_map_ready(self):
        path = ROOT / "artifacts/fitness-locations/singapore_fitness_locations.csv"
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertGreater(len(rows), 1_000)
        self.assertTrue(all(row["full_address"].strip() for row in rows))
        self.assertTrue(all(re.fullmatch(r"\d{6}", row["postal_code"]) and row["postal_code"] != "000000" for row in rows))
        self.assertTrue(all(row["latitude"] and row["longitude"] for row in rows))


if __name__ == "__main__":
    unittest.main()
