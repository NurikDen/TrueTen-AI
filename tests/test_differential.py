import unittest

from scooter.planner import budget_for
from scooter.sim import Simulation
from scooter.validate import official_evaluate

from helpers import load_entry, sample_entries


class DifferentialTests(unittest.TestCase):
    def test_simulator_matches_official_evaluator(self):
        entries = (sample_entries(6, "easy") + sample_entries(6, "medium")
                   + sample_entries(6, "hard"))
        for entry in entries:
            case = load_entry(entry)
            budget = budget_for(case["difficulty"], fast=True)
            simulation = Simulation(case, budget_s=budget, seed_salt="differential", use_sa=True)
            simulation.run_to_end()
            solution = simulation.solution()
            result = official_evaluate(case, solution)
            self.assertTrue(result["complete"], (case["id"], result["unmet_target"]))
            metrics = simulation.metrics()
            self.assertAlmostEqual(result["distance_km"], metrics["distance_km"], places=2)
            self.assertAlmostEqual(result["makespan_minutes"], metrics["makespan_minutes"],
                                   places=2)
            self.assertEqual(result["reroute_count"], 0)


if __name__ == "__main__":
    unittest.main()
