import json
import tempfile
import unittest
from pathlib import Path

from scooter.config import CASES_DIR
from scooter.export import save_outputs
from scooter.model import load_case
from scooter.sim import Simulation
from scooter.validate import independent_check, official_evaluate


class ExportTests(unittest.TestCase):
    def test_strict_schema_and_reports(self):
        case = load_case(CASES_DIR / "easy_daytime_s11.json")
        simulation = Simulation(case, budget_s=0.05, seed_salt="export", use_sa=False)
        simulation.run_to_end()
        solution = simulation.solution()
        reroutes = simulation.reroute_log()
        evaluation = official_evaluate(case, solution)
        self.assertEqual(independent_check(case, solution), [])
        with tempfile.TemporaryDirectory() as folder:
            prefix = Path(folder) / "case.json"
            outputs = save_outputs(prefix, case, solution, reroutes, evaluation)
            saved = json.loads(outputs["solution"].read_text(encoding="utf-8"))
            self.assertEqual(set(saved), {"routes"})
            station_ids = {station["id"] for station in case["stations"]}
            truck_ids = {truck["id"] for truck in case["trucks"]}
            seen = set()
            for route in saved["routes"]:
                self.assertEqual(set(route), {"truck_id", "stops"})
                self.assertIn(route["truck_id"], truck_ids)
                self.assertNotIn(route["truck_id"], seen)
                seen.add(route["truck_id"])
                for stop in route["stops"]:
                    self.assertTrue(set(stop) <= {"station_id", "pickup", "drop", "edge_ids"})
                    self.assertIn(stop["station_id"], station_ids)
            self.assertTrue(outputs["reroutes"].exists())
            self.assertTrue(outputs["report"].exists())
            reroute_data = json.loads(outputs["reroutes"].read_text(encoding="utf-8"))
            self.assertEqual(set(reroute_data), {"reroutes"})
            report = outputs["report"].read_text(encoding="utf-8")
            self.assertIn("Metric 1", report)
            self.assertIn("Metric 2", report)


if __name__ == "__main__":
    unittest.main()
