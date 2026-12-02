import unittest
from unittest.mock import patch

from scooter.graph import Graph
from scooter.imbalance import chunks_for_case
from scooter.model import planner_view
from scooter.planner import (anneal, build_problem, initial_plans, plan_metrics,
                             validate_plan)
from scooter.replan import build_residual
from scooter.sim import Simulation
from scooter.validate import official_evaluate

from helpers import edge_cases, load_entry, sample_entries


class ResidualAnnealingTests(unittest.TestCase):
    def test_residual_search_anneals_from_current_suffix(self):
        case = load_entry(sample_entries(1)[0])
        view = planner_view(case)
        graph = Graph(view)
        chunks = chunks_for_case(view, graph)
        initial_problem = build_problem(view, graph, chunks=chunks)
        warm_start = initial_plans(initial_problem)[0]

        with patch("scooter.replan.anneal", wraps=anneal) as anneal_spy:
            plan, problem, method = build_residual(
                view, graph, chunks, initial_problem.starts, set(),
                warm_start.routes, budget_s=0.3, seed_salt="test", max_iters=100,
            )

        self.assertEqual(anneal_spy.call_count, 1)
        self.assertEqual(anneal_spy.call_args.args[1].routes, warm_start.routes)
        self.assertEqual(method, "insertion")
        validate_plan(problem, plan)
        self.assertLessEqual(plan_metrics(problem, plan)[2],
                             plan_metrics(problem, warm_start)[2] + 1e-12)

    def test_tier2_anneals_a_live_residual_and_remains_valid(self):
        case = next(case for case, _, _ in edge_cases()
                    if case["id"] == "edge_closure_detour")
        simulation = Simulation(case, budget_s=0.3, seed_salt="residual-test")
        simulation.run_to_end()

        result = official_evaluate(case, simulation.solution())
        self.assertTrue(result["complete"])
        self.assertGreaterEqual(simulation.tier_counts["tier2"], 1)
        self.assertTrue(simulation.replan_ms)
        self.assertEqual(simulation.execution_metrics()["unmet_target"], 0)

    def test_residual_plan_route_ids_match_installed_chunks(self):
        case = load_entry(sample_entries(1)[0])
        simulation = Simulation(case, budget_s=0.3, seed_salt="residual-map-test")
        simulation.run_to_end()

        plan = simulation.plan
        for route in plan.routes:
            for event in route:
                self.assertIn(event.chunk_id, plan.chunks)


if __name__ == "__main__":
    unittest.main()
