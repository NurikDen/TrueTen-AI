import copy
import unittest

from scooter.graph import Graph
from scooter.model import load_case, planner_view, without_events
from scooter.planner import plan_metrics, solve_plan
from scooter.sim import Simulation

from helpers import sample_entries


class NoLookAheadTests(unittest.TestCase):
    def test_planner_view_has_no_events(self):
        entry = sample_entries(1, "easy")[0]
        import json
        from scooter.config import BENCH_ROOT
        case = json.loads((BENCH_ROOT / entry["file"]).read_text(encoding="utf-8-sig"))
        view = planner_view(case)
        self.assertFalse(hasattr(view, "events"))
        self.assertNotIn("events", view.as_case())
        with self.assertRaises(KeyError):
            view["events"]

    def test_initial_plan_ignores_events(self):
        entry = sample_entries(1, "medium")[0]
        import json
        from scooter.config import BENCH_ROOT
        case = json.loads((BENCH_ROOT / entry["file"]).read_text(encoding="utf-8-sig"))
        stripped = without_events(copy.deepcopy(case))
        view_a = planner_view(case)
        view_b = planner_view(stripped)
        graph_a = Graph(view_a)
        graph_b = Graph(view_b)
        plan_a, problem_a, _ = solve_plan(view_a, graph_a, budget_s=0.0, use_sa=False)
        plan_b, problem_b, _ = solve_plan(view_b, graph_b, budget_s=0.0, use_sa=False)
        self.assertEqual(plan_a.routes, plan_b.routes)
        self.assertEqual(plan_metrics(problem_a, plan_a)[2], plan_metrics(problem_b, plan_b)[2])
        simulation_a = Simulation(case, budget_s=0.0, use_sa=False)
        simulation_b = Simulation(stripped, budget_s=0.0, use_sa=False)
        self.assertEqual(simulation_a.plan_start.routes, simulation_b.plan_start.routes)


if __name__ == "__main__":
    unittest.main()
