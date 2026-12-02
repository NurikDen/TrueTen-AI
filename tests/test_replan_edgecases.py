import copy
import unittest

from scooter.graph import Graph
from scooter.sim import Simulation
from scooter.validate import official_evaluate

from helpers import edge_cases, load_entry, reference_case, sample_entries


class ReplanTests(unittest.TestCase):
    def test_detour_triggers_tier2(self):
        case = next(case for case, _, _ in edge_cases() if case["id"] == "edge_closure_detour")
        case = copy.deepcopy(case)
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        self.assertGreaterEqual(simulation.tier_counts["tier2"], 1)
        self.assertTrue(official_evaluate(case, simulation.solution())["complete"])

    def test_cut_edge_forces_residual_or_incomplete(self):
        case = reference_case("cut", closure=1)
        case["events"][0]["edge_ids"].extend(["X_C", "C_X"])
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        solution = simulation.solution()
        result = official_evaluate(case, solution)
        self.assertFalse(result["complete"])
        self.assertGreaterEqual(simulation.tier_counts["tier2"] + simulation.tier_counts["tier3"], 1)
        for route in solution["routes"]:
            for stop in route["stops"]:
                self.assertNotIn("X_D", stop["edge_ids"])
                self.assertNotIn("X_C", stop["edge_ids"])

    def test_no_solution_enters_closed_edge_across_reference_cases(self):
        for case, _, _ in edge_cases():
            if case["id"] == "edge_closure_during_traversal":
                continue
            simulation = Simulation(copy.deepcopy(case), budget_s=0.0, use_sa=False)
            simulation.run_to_end()
            solution = simulation.solution()
            official_evaluate(case, solution)
            closed = set(simulation.closed)
            for route in solution["routes"]:
                for stop in route["stops"]:
                    self.assertTrue(closed.isdisjoint(stop["edge_ids"]), case["id"])

    def test_two_simultaneous_closures_force_detours_for_two_vans(self):
        case = _two_van_two_closure_case()
        simulation = Simulation(case, budget_s=0.0, use_sa=False)
        simulation.run_to_end()
        solution = simulation.solution()
        result = official_evaluate(case, solution)
        self.assertTrue(result["complete"])
        self.assertGreaterEqual(simulation.tier_counts["tier1"] + simulation.tier_counts["tier2"], 1)
        blocked = {"X_D", "X_E"}
        detour_edges = {"X_Y", "Y_D", "Y_E"}
        for route in solution["routes"]:
            route_edges = {edge for stop in route["stops"] for edge in stop["edge_ids"]}
            self.assertTrue(route_edges & detour_edges)
            self.assertTrue(blocked.isdisjoint(route_edges))


def _two_van_two_closure_case():
    def edge(edge_id, source, target, km=1.0, minutes=2.0):
        return {
            "id": edge_id,
            "from": source,
            "to": target,
            "distance_km": km,
            "travel_minutes": {period: minutes for period in
                               ("morning", "daytime", "evening", "night")},
        }

    return {
        "version": 2,
        "id": "edge_two_van_two_closure",
        "difficulty": "edge",
        "period": "morning",
        "day_type": "weekday",
        "deadline_minutes": 180,
        "synthetic": True,
        "distance_model": "weighted_graph",
        "nodes": [{"id": node} for node in ("A", "B", "X", "Y", "D", "E")],
        "edges": [
            edge("A_X", "A", "X"),
            edge("X_D", "X", "D", km=0.5, minutes=1),
            edge("A_Y", "A", "Y"),
            edge("Y_D", "Y", "D", km=1.5, minutes=3),
            edge("X_Y", "X", "Y"),
            edge("B_X", "B", "X"),
            edge("X_E", "X", "E", km=0.5, minutes=1),
            edge("B_Y", "B", "Y"),
            edge("Y_E", "Y", "E", km=1.5, minutes=3),
        ],
        "stations": [
            {"id": "a", "node_id": "A", "available": 10, "target": 0},
            {"id": "b", "node_id": "B", "available": 10, "target": 0},
            {"id": "d", "node_id": "D", "available": 65, "target": 75},
            {"id": "e", "node_id": "E", "available": 65, "target": 75},
        ],
        "trucks": [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
            {"id": "v1", "start_node_id": "B", "capacity": 10, "initial_load": 0},
        ],
        "events": [{"at_minute": 1, "edge_ids": ["X_D", "X_E"]}],
    }


if __name__ == "__main__":
    unittest.main()
