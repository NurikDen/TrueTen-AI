"""Residual-problem construction used by dynamic re-planning tiers 2 and 3."""

import math
import random

from .planner import (Event, Plan, Problem, build_problem, construct_cheapest_insertion,
                      BUDGETS, DEFAULT_ITERS, anneal, case_seed, plan_metrics,
                      route_metrics, validate_plan)

THETA = 0.2


def _free_ids(problem: Problem):
    return sorted(cid for cid in problem.chunks if cid not in problem.pre_picked)


def greedy_residual(problem: Problem, initial_routes) -> Plan:
    routes = [list(route) for route in initial_routes]
    for cid in _free_ids(problem):
        chunk = problem.chunks[cid]
        pickup, drop = Event(cid, "P"), Event(cid, "D")
        best = None
        for van in range(len(routes)):
            candidate = routes[van] + [pickup, drop]
            metrics = route_metrics(problem, problem.chunks, van, candidate)
            if metrics is None:
                continue
            score = (metrics[1], metrics[0], van)
            if best is None or score < best[0]:
                best = (score, van, candidate)
        if best is None:
            raise ValueError(f"greedy residual failed on chunk {cid}")
        _, van, candidate = best
        routes[van] = candidate
    plan = Plan(dict(problem.chunks), routes, list(problem.truck_ids))
    validate_plan(problem, plan)
    return plan


def build_residual(case, graph, chunks, starts, pre_picked, initial_routes, budget_s=0.0,
                   seed_salt="", max_iters=None):
    problem = build_problem(case, graph, starts=starts, pre_picked=pre_picked, chunks=chunks)
    truck_count = len(problem.truck_ids)
    suffix_routes = [list(route) for route in initial_routes[:truck_count]]
    suffix_routes.extend([] for _ in range(truck_count - len(suffix_routes)))
    bound_routes = [
        [event for event in route
         if event.chunk_id in problem.pre_picked and event.kind == "D"]
        for route in suffix_routes
    ]
    feasible_starts = []
    warm_plan = Plan(dict(problem.chunks), suffix_routes, list(problem.truck_ids))
    try:
        validate_plan(problem, warm_plan)
        objective = plan_metrics(problem, warm_plan)[2]
        if math.isfinite(objective):
            feasible_starts.append((objective, warm_plan, "warm_start"))
    except (AssertionError, ValueError):
        pass

    try:
        insertion_plan = construct_cheapest_insertion(
            problem, initial_routes=bound_routes)
        validate_plan(problem, insertion_plan)
        objective = plan_metrics(problem, insertion_plan)[2]
        if math.isfinite(objective):
            feasible_starts.append((objective, insertion_plan, "insertion"))
    except (AssertionError, ValueError):
        pass

    if not feasible_starts:
        fallback = greedy_residual(problem, bound_routes)
        return fallback, problem, "greedy"

    best = min(feasible_starts, key=lambda item: item[0])
    anneal_start = next(
        (plan for _, plan, method in feasible_starts if method == "warm_start"),
        best[1],
    )
    if budget_s > 0:
        difficulty = case.get("difficulty", "unknown")
        if max_iters is None:
            nominal = max(1e-9, BUDGETS.get(difficulty, BUDGETS["unknown"]))
            base_iters = DEFAULT_ITERS.get(difficulty, DEFAULT_ITERS["unknown"])
            max_iters = max(200, int(round(base_iters * budget_s / nominal)))
        seed = case_seed(case["id"], seed_salt or "tier2")
        optimized = anneal(
            problem, anneal_start, budget_s, random.Random(seed),
            max_iters=max_iters,
        )
        validate_plan(problem, optimized)
        objective = plan_metrics(problem, optimized)[2]
        if math.isfinite(objective) and objective < best[0]:
            best = (objective, optimized, "annealed")
    return best[1], problem, "insertion"


def reroute_record(at_minute, truck_id, node_id, station_id, closed_edge_ids,
                   old_edge_ids, new_edge_ids):
    return {
        "at_minute": at_minute,
        "truck_id": truck_id,
        "node_id": node_id,
        "station_id": station_id,
        "closed_edge_ids": sorted(closed_edge_ids),
        "old_edge_ids": list(old_edge_ids),
        "new_edge_ids": list(new_edge_ids) if new_edge_ids is not None else None,
    }
