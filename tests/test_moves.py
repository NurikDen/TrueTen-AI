import math
import random
import unittest
from unittest.mock import patch

from scooter.graph import Graph
from scooter.imbalance import Chunk, supply_demand
from scooter.model import planner_view
from scooter.moves import propose_move
from scooter.planner import (_plan_metrics_after_move, _route_metrics_by_van, build_problem,
                             plan_metrics, route_metrics, solve_plan, validate_plan)
from scooter.planner import _probe_temperature

from helpers import load_entry, sample_entries


class MoveTests(unittest.TestCase):
    def test_candidate_recalculates_only_changed_route(self):
        case = load_entry(sample_entries(1)[0])
        view = planner_view(case)
        graph = Graph(view)
        plan, problem, _ = solve_plan(view, graph, budget_s=0.0, use_sa=False)
        van = next(index for index, route in enumerate(plan.routes) if len(route) >= 2)
        candidate = plan.copy()
        candidate.routes[van] = list(reversed(candidate.routes[van]))
        cached_routes = _route_metrics_by_van(problem, plan)

        with patch("scooter.planner.route_metrics", wraps=route_metrics) as metric_spy:
            cached_result, updated_routes = _plan_metrics_after_move(
                problem, plan, candidate, cached_routes)

        self.assertEqual(metric_spy.call_count, 1)
        self.assertEqual(cached_result, plan_metrics(problem, candidate))
        self.assertEqual(updated_routes[van], route_metrics(
            problem, candidate.chunks, van, candidate.routes[van]))

    def test_candidate_recalculates_route_when_chunk_changes(self):
        case = load_entry(sample_entries(1)[0])
        view = planner_view(case)
        graph = Graph(view)
        plan, problem, _ = solve_plan(view, graph, budget_s=0.0, use_sa=False)
        chunk_id = next(iter(plan.chunks))
        chunk = plan.chunks[chunk_id]
        alternate_source = next(
            station["id"] for station in view["stations"]
            if station["id"] != chunk.src
            and station["available"] > station["target"]
        )
        candidate = plan.copy()
        candidate.chunks[chunk_id] = Chunk(
            chunk.id, alternate_source, chunk.dst, chunk.q)
        affected_vans = {
            van for van, route in enumerate(plan.routes)
            if any(event.chunk_id == chunk_id for event in route)
        }
        cached_routes = _route_metrics_by_van(problem, plan)

        with patch("scooter.planner.route_metrics", wraps=route_metrics) as metric_spy:
            cached_result, _ = _plan_metrics_after_move(
                problem, plan, candidate, cached_routes)

        self.assertEqual(metric_spy.call_count, len(affected_vans))
        self.assertEqual(cached_result, plan_metrics(problem, candidate))

    def test_random_moves_stay_feasible(self):
        rng = random.Random(987)
        for entry in sample_entries(5):
            case = load_entry(entry)
            view = planner_view(case)
            graph = Graph(view)
            plan, problem, _ = solve_plan(view, graph, budget_s=0.0, use_sa=False)
            validate_plan(problem, plan)
            supply, demand = supply_demand(view)
            for _ in range(250):
                candidate = propose_move(plan, problem, rng)
                if candidate is None:
                    continue
                km, makespan, objective = plan_metrics(problem, candidate)
                if not math.isfinite(objective):
                    continue
                validate_plan(problem, candidate)
                used_supply = {}
                used_demand = {}
                for chunk in candidate.chunks.values():
                    used_supply[chunk.src] = used_supply.get(chunk.src, 0) + chunk.q
                    used_demand[chunk.dst] = used_demand.get(chunk.dst, 0) + chunk.q
                for station, quantity in used_supply.items():
                    self.assertLessEqual(quantity, supply[station])
                for station, quantity in used_demand.items():
                    self.assertLessEqual(quantity, demand[station])
                plan = candidate


if __name__ == "__main__":
    unittest.main()
