import copy
import unittest

from scooter.sim import Simulation
from scooter.validate import official_evaluate

from helpers import edge_cases, reference_case


class SimSemanticsTests(unittest.TestCase):
    def test_reference_cases(self):
        for case, _, expected in edge_cases():
            simulation = Simulation(case, budget_s=0.0, use_sa=False)
            simulation.run_to_end()
            solution = simulation.solution()
            result = official_evaluate(case, solution)
            self.assertTrue(result["complete"], case["id"])
            self.assertEqual(result["unmet_target"], 0, case["id"])
            if case["id"] == "edge_closure_detour":
                self.assertAlmostEqual(result["distance_km"], 4.9)
                self.assertAlmostEqual(result["makespan_minutes"], 8.0)
            if case["id"] == "edge_closure_at_junction":
                self.assertAlmostEqual(result["distance_km"], 3.4)
                self.assertAlmostEqual(result["makespan_minutes"], 8.0)
            if case["id"] == "edge_closure_during_traversal":
                self.assertEqual(simulation.reroutes, [])
                self.assertAlmostEqual(result["makespan_minutes"], 4.0)

    def test_event_applied_before_entry_in_same_minute(self):
        case = reference_case("same_minute", closure=2)
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        result = official_evaluate(case, simulation.solution())
        self.assertTrue(result["complete"])
        for route in simulation.solution()["routes"]:
            for stop in route["stops"]:
                self.assertNotIn("X_D", stop["edge_ids"])
        self.assertTrue(simulation.reroutes)

    def test_van_on_closing_edge_completes_it(self):
        case = reference_case("during", closure=3)
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        solution = simulation.solution()
        result = official_evaluate(case, solution)
        self.assertTrue(result["complete"])
        route = solution["routes"][0]
        self.assertIn("X_D", route["stops"][-1]["edge_ids"])

    def test_two_simultaneous_closures(self):
        case = reference_case("two", closure=2)
        case["events"].append({"at_minute": 2, "edge_ids": ["X_C", "C_X"]})
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        solution = simulation.solution()
        result = official_evaluate(case, solution)
        self.assertFalse(result["complete"])
        closed = {"X_D", "D_X", "X_C", "C_X"}
        for route in solution["routes"]:
            for stop in route["stops"]:
                self.assertTrue(closed.isdisjoint(stop["edge_ids"]))

    def test_closure_at_minute_zero(self):
        case = reference_case("zero")
        case["events"] = [{"at_minute": 0, "edge_ids": ["X_D", "D_X"]}]
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        solution = simulation.solution()
        self.assertFalse(simulation.graph.is_open("X_D"))
        for route in solution["routes"]:
            for stop in route["stops"]:
                self.assertNotIn("X_D", stop["edge_ids"])

    def test_closure_after_finish_has_no_effect(self):
        case = reference_case("late", closure=100)
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        result = official_evaluate(case, simulation.solution())
        self.assertTrue(result["complete"])
        self.assertFalse(simulation.reroutes)


if __name__ == "__main__":
    unittest.main()
