import unittest

from scooter.config import CASES_DIR
from scooter.model import load_case
from scooter.planner import budget_for, plan_metrics, solve_plan
from scooter.graph import Graph
from scooter.model import planner_view
from scooter.sim import Simulation


class DeterminismTests(unittest.TestCase):
    def test_same_seed_same_plan_under_fixed_iteration_budget(self):
        case = load_case(CASES_DIR / "hard_daytime_s11.json")
        graph = Graph(planner_view(case))
        first, problem_a, stats_a = solve_plan(
            case, graph, budget_s=budget_for("hard"), seed_salt="determinism", use_sa=True)
        second, problem_b, stats_b = solve_plan(
            case, graph, budget_s=budget_for("hard"), seed_salt="determinism", use_sa=True)
        self.assertEqual(first.routes, second.routes)
        self.assertEqual(first.chunks, second.chunks)
        self.assertEqual(stats_a, stats_b)

    def test_plan_never_worse_than_own_construction_start(self):
        for case_id in ("easy_daytime_s11", "medium_daytime_s11", "hard_daytime_s11"):
            case = load_case(CASES_DIR / f"{case_id}.json")
            graph = Graph(planner_view(case))
            plan, problem, stats = solve_plan(
                case, graph, budget_s=budget_for(case["difficulty"]), seed_salt="safeguard")
            _, _, final_j = plan_metrics(problem, plan)
            self.assertLessEqual(final_j, stats["start_objective"] + 1e-9)

    def test_simulation_reruns_are_identical(self):
        case = load_case(CASES_DIR / "easy_evening_s90.json")
        first = Simulation(case, budget_s=budget_for("easy"), seed_salt="rerun")
        second = Simulation(case, budget_s=budget_for("easy"), seed_salt="rerun")
        first.run_to_end()
        second.run_to_end()
        self.assertEqual(first.solution(), second.solution())
        self.assertEqual(first.metrics()["distance_km"], second.metrics()["distance_km"])
        self.assertEqual(first.metrics()["makespan_minutes"],
                         second.metrics()["makespan_minutes"])


if __name__ == "__main__":
    unittest.main()
