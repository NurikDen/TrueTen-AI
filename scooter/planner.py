"""Route construction and simulated annealing for scooter rebalancing."""

import hashlib
import math
import random
import time
from dataclasses import dataclass, field, replace

from .graph import Graph, Matrices
from .imbalance import Chunk, chunks_for_case, verify_chunks
from .model import station_nodes, truck_capacity, truck_starts

EPS = 0.01
BUDGETS = {"easy": 0.3, "medium": 1.0, "hard": 3.0, "edge": 0.05, "unknown": 0.5}
DEFAULT_ITERS = {"easy": 12000, "medium": 22000, "hard": 20000, "edge": 800,
                 "unknown": 8000}


@dataclass(frozen=True, slots=True)
class Event:
    chunk_id: int
    kind: str


@dataclass
class Plan:
    chunks: dict[int, Chunk]
    routes: list[list[Event]]
    truck_ids: list[str]

    def copy(self) -> "Plan":
        return Plan(dict(self.chunks), [list(route) for route in self.routes], list(self.truck_ids))


@dataclass
class Problem:
    chunks: dict[int, Chunk]
    truck_ids: list[str]
    starts: list[tuple[str, float, int]]
    station_node: dict[str, str]
    matrices: Matrices
    capacity: int
    deadline: float
    eps: float = EPS
    pre_picked: set[int] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class Stop:
    station_id: str
    pickup: int = 0
    drop: int = 0


def case_seed(case_id: str, salt: str = "") -> int:
    digest = hashlib.sha256(f"{case_id}:{salt}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16)


def budget_for(difficulty: str, fast: bool = False, scale: float = 1.0) -> float:
    budget = BUDGETS.get(difficulty, 0.5) * scale
    if fast:
        budget *= 0.2
    return budget


def build_problem(case, graph: Graph, starts=None, pre_picked=None, chunks=None,
                  eps: float = EPS) -> Problem:
    if chunks is None:
        chunks = chunks_for_case(case, graph)
        verify_chunks(case, list(chunks))
    chunk_map = {chunk.id: chunk for chunk in chunks}
    station_node = station_nodes(case)
    truck_ids = [truck["id"] for truck in case["trucks"]]
    if starts is None:
        node_by_truck = truck_starts(case)
        starts = [(node_by_truck[tid], 0.0, 0) for tid in truck_ids]
    return Problem(
        chunks=chunk_map,
        truck_ids=truck_ids,
        starts=starts,
        station_node=station_node,
        matrices=graph.matrices("shortest"),
        capacity=truck_capacity(case),
        deadline=float(case["deadline_minutes"]),
        eps=eps,
        pre_picked=set(pre_picked or ()),
    )


def route_metrics(problem: Problem, chunks: dict[int, Chunk], van: int, route: list[Event]):
    node, clock, load = problem.starts[van]
    km = 0.0
    seen_pickups: set[int] = set()
    for event in route:
        chunk = chunks.get(event.chunk_id)
        if chunk is None:
            return None
        station = chunk.src if event.kind == "P" else chunk.dst
        target = problem.station_node[station]
        if target != node:
            distance = problem.matrices.km(node, target)
            minutes = problem.matrices.minutes(node, target)
            if not math.isfinite(distance) or not math.isfinite(minutes):
                return None
            km += distance
            clock += minutes
            node = target
        if event.kind == "P":
            if event.chunk_id in problem.pre_picked:
                return None
            load += chunk.q
            seen_pickups.add(event.chunk_id)
            if load > problem.capacity:
                return None
        else:
            if event.chunk_id in problem.pre_picked:
                if load < chunk.q:
                    return None
            elif event.chunk_id not in seen_pickups:
                return None
            load -= chunk.q
            if load < 0:
                return None
        if clock > problem.deadline + 1e-9:
            return None
    return km, clock, load


def _route_metrics_by_van(problem: Problem, plan: Plan):
    return [route_metrics(problem, plan.chunks, van, route)
            for van, route in enumerate(plan.routes)]


def _summarize_route_metrics(problem: Problem, route_metrics_by_van):
    if any(metrics is None for metrics in route_metrics_by_van):
        return math.inf, math.inf, math.inf
    total_km = sum(metrics[0] for metrics in route_metrics_by_van)
    makespan = max((metrics[1] for metrics in route_metrics_by_van), default=0.0)
    return total_km, makespan, total_km + problem.eps * makespan


def plan_metrics(problem: Problem, plan: Plan):
    return _summarize_route_metrics(problem, _route_metrics_by_van(problem, plan))


def _plan_metrics_after_move(problem: Problem, previous: Plan, candidate: Plan,
                             previous_route_metrics):
    candidate_route_metrics = list(previous_route_metrics)
    for van, route in enumerate(candidate.routes):
        old_route = previous.routes[van]
        same_inputs = route == old_route and all(
            previous.chunks.get(event.chunk_id) == candidate.chunks.get(event.chunk_id)
            for event in old_route
        )
        if not same_inputs:
            candidate_route_metrics[van] = route_metrics(
                problem, candidate.chunks, van, route)
    return (_summarize_route_metrics(problem, candidate_route_metrics),
            candidate_route_metrics)


def _insertion_candidate(route: list[Event], pickup: Event, drop: Event, i: int, j: int) -> list[Event]:
    return route[:i] + [pickup] + route[i:j] + [drop] + route[j:]


def construct_cheapest_insertion(problem: Problem, order=None, initial_routes=None) -> Plan:
    routes = [list(route) for route in (initial_routes or [[] for _ in problem.truck_ids])]
    route_info = []
    for van, route in enumerate(routes):
        metrics = route_metrics(problem, problem.chunks, van, route)
        if metrics is None:
            raise ValueError("infeasible initial route for residual plan")
        route_info.append((metrics[0], metrics[1]))
    free = [cid for cid in problem.chunks if cid not in problem.pre_picked]
    if order is not None:
        free.sort(key=order)
    else:
        free.sort(key=lambda cid: (-problem.chunks[cid].q, cid))
    for cid in free:
        chunk = problem.chunks[cid]
        pickup = Event(cid, "P")
        drop = Event(cid, "D")
        best = None
        base_km = sum(info[0] for info in route_info)
        base_makespan = max(info[1] for info in route_info)
        for van in range(len(routes)):
            route = routes[van]
            old_km, old_time = route_info[van]
            for i in range(len(route) + 1):
                for j in range(i, len(route) + 1):
                    candidate = _insertion_candidate(route, pickup, drop, i, j)
                    metrics = route_metrics(problem, problem.chunks, van, candidate)
                    if metrics is None:
                        continue
                    new_km, new_time, _ = metrics
                    candidate_km = base_km - old_km + new_km
                    candidate_makespan = max(base_makespan, new_time)
                    objective = candidate_km + problem.eps * candidate_makespan
                    if best is None or objective < best[0] - 1e-12:
                        best = (objective, van, i, j, candidate, new_km, new_time)
        if best is None:
            raise ValueError(f"no feasible insertion for chunk {cid}")
        _, van, _, _, candidate, new_km, new_time = best
        routes[van] = candidate
        route_info[van] = (new_km, new_time)
    return Plan(dict(problem.chunks), routes, list(problem.truck_ids))


def greedy_assignment(problem: Problem) -> Plan:
    routes: list[list[Event]] = [[] for _ in problem.truck_ids]
    clocks = [start[1] for start in problem.starts]
    nodes = [start[0] for start in problem.starts]
    chunks = sorted(problem.chunks.values(), key=lambda chunk: (chunk.dst, -chunk.q, chunk.src, chunk.id))
    for chunk in chunks:
        if chunk.id in problem.pre_picked:
            continue
        best = None
        for van in range(len(routes)):
            target_src = problem.station_node[chunk.src]
            target_dst = problem.station_node[chunk.dst]
            approach_km = problem.matrices.km(nodes[van], target_src)
            leg_km = problem.matrices.km(target_src, target_dst)
            approach = problem.matrices.minutes(nodes[van], target_src)
            leg = problem.matrices.minutes(target_src, target_dst)
            if not all(math.isfinite(x) for x in (approach_km, leg_km, approach, leg)):
                continue
            finish = clocks[van] + approach + leg
            if finish > problem.deadline + 1e-9:
                continue
            candidate = routes[van] + [Event(chunk.id, "P"), Event(chunk.id, "D")]
            metrics = route_metrics(problem, problem.chunks, van, candidate)
            if metrics is None:
                continue
            score = (metrics[1], (approach_km + leg_km) / max(1, chunk.q), van)
            if best is None or score < best[0]:
                best = (score, van, candidate, metrics)
        if best is None:
            raise ValueError("greedy assignment failed")
        _, van, candidate, metrics = best
        routes[van] = candidate
        clocks[van] = metrics[1]
        nodes[van] = problem.station_node[chunk.dst]
    return Plan(dict(problem.chunks), routes, list(problem.truck_ids))


def _probe_temperature(problem: Problem, plan: Plan, rng: random.Random, probes: int = 200,
                       route_metrics_by_van=None) -> float:
    from .moves import propose_move

    deltas = []
    if route_metrics_by_van is None:
        route_metrics_by_van = _route_metrics_by_van(problem, plan)
    current_km, current_makespan, current_j = _summarize_route_metrics(
        problem, route_metrics_by_van)
    if not math.isfinite(current_j):
        return 1.0
    for _ in range(probes):
        candidate = propose_move(plan, problem, rng)
        if candidate is None:
            continue
        (km, makespan, objective), _ = _plan_metrics_after_move(
            problem, plan, candidate, route_metrics_by_van)
        if not math.isfinite(objective):
            continue
        delta = objective - current_j
        if delta > 1e-12:
            deltas.append(delta)
    if not deltas:
        return max(1e-4, 0.01 * max(1.0, current_j))
    deltas.sort()
    median = deltas[len(deltas) // 2]
    return max(1e-6, -median / math.log(0.6))


def anneal(problem: Problem, initial: Plan, budget_s: float | None, rng: random.Random,
           alpha: float = 0.995, restarts: int = 5, max_iters: int | None = None) -> Plan:
    from .moves import propose_move

    started = time.perf_counter()
    initial_route_metrics = _route_metrics_by_van(problem, initial)
    initial_km, initial_makespan, initial_j = _summarize_route_metrics(
        problem, initial_route_metrics)
    if not math.isfinite(initial_j):
        raise ValueError("initial plan is infeasible")
    best = initial
    best_j = initial_j
    temperature = _probe_temperature(
        problem, initial, rng, route_metrics_by_van=initial_route_metrics)
    per_restart = budget_s / restarts if budget_s else None
    for _ in range(restarts):
        current = initial
        current_j = initial_j
        current_route_metrics = list(initial_route_metrics)
        local_temperature = temperature
        restart_deadline = None if per_restart is None else time.perf_counter() + per_restart
        iterations = 0
        while True:
            if max_iters is not None and iterations >= max_iters // restarts:
                break
            iterations += 1
            if max_iters is None and restart_deadline is not None:
                if (iterations % 32 == 0 or time.perf_counter() >= restart_deadline) and \
                        time.perf_counter() >= restart_deadline:
                    break
            if budget_s is None and max_iters is None and time.perf_counter() - started > 1.0:
                break
            candidate = propose_move(current, problem, rng)
            if candidate is None:
                continue
            (km, makespan, objective), candidate_route_metrics = _plan_metrics_after_move(
                problem, current, candidate, current_route_metrics)
            if not math.isfinite(objective):
                continue
            delta = objective - current_j
            if delta <= 1e-12 or rng.random() < math.exp(-delta / max(local_temperature, 1e-9)):
                current = candidate
                current_j = objective
                current_route_metrics = candidate_route_metrics
                if objective < best_j - 1e-12:
                    best = candidate
                    best_j = objective
            local_temperature = max(1e-9, local_temperature * alpha)
    return best


def initial_plans(problem: Problem) -> list[Plan]:
    plans = []
    try:
        plans.append(construct_cheapest_insertion(problem))
    except ValueError:
        pass
    try:
        plans.append(greedy_assignment(problem))
    except ValueError:
        pass
    if not plans:
        raise ValueError("could not build any initial plan")
    return plans


def solve_plan(case, graph: Graph, budget_s: float | None = None, seed_salt: str = "",
               use_sa: bool = True, alpha: float = 0.995, restarts: int = 5,
               max_iters: int | None = None, starts=None, pre_picked=None,
               initial_routes=None, chunks=None, eps: float = EPS) -> tuple[Plan, Problem, dict]:
    problem = build_problem(case, graph, starts=starts, pre_picked=pre_picked, chunks=chunks,
                            eps=eps)
    if initial_routes is not None:
        plans = [construct_cheapest_insertion(problem, initial_routes=initial_routes)]
    else:
        plans = initial_plans(problem)
    best = min(plans, key=lambda p: plan_metrics(problem, p)[2])
    km, makespan, objective = plan_metrics(problem, best)
    stats = {"start_km": km, "start_makespan": makespan, "start_objective": objective,
             "construction": "cheapest_insertion" if best is plans[0] else "greedy_assignment"}
    if use_sa and budget_s is not None and budget_s > 0:
        rng = random.Random(case_seed(case["id"], seed_salt or "sa"))
        if max_iters is None:
            difficulty = case.get("difficulty", "unknown")
            nominal = max(1e-9, BUDGETS.get(difficulty, 0.5))
            base = DEFAULT_ITERS.get(difficulty, DEFAULT_ITERS["unknown"])
            max_iters = max(200, int(round(base * budget_s / nominal)))
        annealed = anneal(problem, best, budget_s, rng, alpha=alpha, restarts=restarts,
                          max_iters=max_iters)
        km2, makespan2, objective2 = plan_metrics(problem, annealed)
        if objective2 <= objective:
            best = annealed
            stats.update({"sa_km": km2, "sa_makespan": makespan2, "sa_objective": objective2})
    return best, problem, stats


def decode_stops(problem: Problem, plan: Plan) -> list[list[Stop]]:
    decoded = []
    for route in plan.routes:
        stops: list[Stop] = []
        for event in route:
            chunk = plan.chunks[event.chunk_id]
            station = chunk.src if event.kind == "P" else chunk.dst
            pickup = chunk.q if event.kind == "P" else 0
            drop = chunk.q if event.kind == "D" else 0
            if stops and stops[-1].station_id == station:
                previous = stops[-1]
                stops[-1] = Stop(station, previous.pickup + pickup, previous.drop + drop)
            else:
                stops.append(Stop(station, pickup, drop))
        decoded.append(stops)
    return decoded


def validate_plan(problem: Problem, plan: Plan) -> None:
    counts: dict[int, dict[str, int]] = {cid: {"P": 0, "D": 0} for cid in plan.chunks}
    for van, route in enumerate(plan.routes):
        seen = set()
        for event in route:
            assert event.chunk_id in plan.chunks, event
            counts[event.chunk_id][event.kind] += 1
            if event.kind == "P":
                seen.add(event.chunk_id)
            else:
                assert event.chunk_id in seen or event.chunk_id in problem.pre_picked, (van, event)
        metrics = route_metrics(problem, plan.chunks, van, route)
        assert metrics is not None, (van, route)
    for cid in plan.chunks:
        if cid in problem.pre_picked:
            assert counts[cid] == {"P": 0, "D": 1}, (cid, counts[cid])
        else:
            assert counts[cid] == {"P": 1, "D": 1}, (cid, counts[cid])


def with_chunk_ids(problem: Problem, chunks: list[Chunk]) -> Problem:
    return replace(problem, chunks={chunk.id: chunk for chunk in chunks})
