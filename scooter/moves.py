"""Neighbourhood operators for simulated annealing."""

import random

from .imbalance import Chunk
from .planner import Event, Plan, Problem


def _find_chunk(route: list[Event], chunk_id: int):
    positions = [i for i, event in enumerate(route) if event.chunk_id == chunk_id]
    if len(positions) != 2:
        return None
    return positions[0], positions[1]


def _remove_chunk(route: list[Event], chunk_id: int):
    return [event for event in route if event.chunk_id != chunk_id]


def _insert_pair(route: list[Event], pickup: Event, drop: Event, rng: random.Random):
    n = len(route)
    i = rng.randint(0, n)
    j = rng.randint(i, n)
    return route[:i] + [pickup] + route[i:j] + [drop] + route[j:]


def _move_relocate(plan: Plan, problem: Problem, rng: random.Random):
    sources = [van for van, route in enumerate(plan.routes) if route]
    if not sources:
        return None
    van_a = rng.choice(sources)
    chunk_id = rng.choice(sorted({event.chunk_id for event in plan.routes[van_a]}))
    van_b = rng.randrange(len(plan.routes))
    routes = [list(route) for route in plan.routes]
    routes[van_a] = _remove_chunk(routes[van_a], chunk_id)
    routes[van_b] = _insert_pair(routes[van_b], Event(chunk_id, "P"), Event(chunk_id, "D"), rng)
    return Plan(plan.chunks, routes, plan.truck_ids)


def _move_swap(plan: Plan, problem: Problem, rng: random.Random):
    nonempty = [van for van, route in enumerate(plan.routes) if route]
    if len(nonempty) < 2:
        return None
    van_a, van_b = rng.sample(nonempty, 2)
    chunk_a = rng.choice(sorted({event.chunk_id for event in plan.routes[van_a]}))
    chunk_b = rng.choice(sorted({event.chunk_id for event in plan.routes[van_b]}))
    routes = [list(route) for route in plan.routes]
    routes[van_a] = _remove_chunk(routes[van_a], chunk_a)
    routes[van_b] = _remove_chunk(routes[van_b], chunk_b)
    routes[van_a] = _insert_pair(routes[van_a], Event(chunk_b, "P"), Event(chunk_b, "D"), rng)
    routes[van_b] = _insert_pair(routes[van_b], Event(chunk_a, "P"), Event(chunk_a, "D"), rng)
    return Plan(plan.chunks, routes, plan.truck_ids)


def _move_reverse(plan: Plan, problem: Problem, rng: random.Random):
    candidates = [van for van, route in enumerate(plan.routes) if len(route) >= 2]
    if not candidates:
        return None
    van = rng.choice(candidates)
    route = plan.routes[van]
    i = rng.randrange(len(route) - 1)
    j = rng.randrange(i + 2, len(route) + 1)
    candidate = route[:i] + list(reversed(route[i:j])) + route[j:]
    routes = [list(item) for item in plan.routes]
    routes[van] = candidate
    return Plan(plan.chunks, routes, plan.truck_ids)


def _move_split(plan: Plan, problem: Problem, rng: random.Random):
    candidates = []
    for van, route in enumerate(plan.routes):
        for chunk_id in {event.chunk_id for event in route}:
            if chunk_id in problem.pre_picked:
                continue
            if plan.chunks[chunk_id].q >= 2:
                candidates.append((van, chunk_id))
    if not candidates:
        return None
    van, chunk_id = rng.choice(candidates)
    chunk = plan.chunks[chunk_id]
    first = rng.randint(1, chunk.q - 1)
    second = chunk.q - first
    new_id = max(plan.chunks) + 1
    chunks = dict(plan.chunks)
    del chunks[chunk_id]
    chunks[new_id] = Chunk(new_id, chunk.src, chunk.dst, first)
    chunks[new_id + 1] = Chunk(new_id + 1, chunk.src, chunk.dst, second)
    routes = [list(route) for route in plan.routes]
    routes[van] = _remove_chunk(routes[van], chunk_id)
    routes[van] = _insert_pair(routes[van], Event(new_id, "P"), Event(new_id, "D"), rng)
    van_b = rng.randrange(len(routes))
    routes[van_b] = _insert_pair(routes[van_b], Event(new_id + 1, "P"), Event(new_id + 1, "D"), rng)
    return Plan(chunks, routes, plan.truck_ids)


def _move_merge(plan: Plan, problem: Problem, rng: random.Random):
    candidates = []
    for van, route in enumerate(plan.routes):
        ids = sorted({event.chunk_id for event in route})
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                ca, cb = plan.chunks[ids[a]], plan.chunks[ids[b]]
                if ids[a] in problem.pre_picked or ids[b] in problem.pre_picked:
                    continue
                if ca.src == cb.src and ca.dst == cb.dst and ca.q + cb.q <= problem.capacity:
                    candidates.append((van, ids[a], ids[b]))
    if not candidates:
        return None
    van, id_a, id_b = rng.choice(candidates)
    chunk_a, chunk_b = plan.chunks[id_a], plan.chunks[id_b]
    new_id = max(plan.chunks) + 1
    chunks = dict(plan.chunks)
    del chunks[id_a]
    del chunks[id_b]
    chunks[new_id] = Chunk(new_id, chunk_a.src, chunk_a.dst, chunk_a.q + chunk_b.q)
    routes = [list(route) for route in plan.routes]
    routes[van] = _remove_chunk(routes[van], id_a)
    routes[van] = _remove_chunk(routes[van], id_b)
    routes[van] = _insert_pair(routes[van], Event(new_id, "P"), Event(new_id, "D"), rng)
    return Plan(chunks, routes, plan.truck_ids)


def _move_resource(plan: Plan, problem: Problem, rng: random.Random):
    candidates = [cid for cid in plan.chunks if cid not in problem.pre_picked]
    by_q: dict[int, list[int]] = {}
    for cid in candidates:
        by_q.setdefault(plan.chunks[cid].q, []).append(cid)
    pairs = []
    for ids in by_q.values():
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                if plan.chunks[ids[a]].dst != plan.chunks[ids[b]].dst:
                    pairs.append((ids[a], ids[b]))
    if not pairs:
        return None
    id_a, id_b = rng.choice(pairs)
    ca, cb = plan.chunks[id_a], plan.chunks[id_b]
    chunks = dict(plan.chunks)
    chunks[id_a] = Chunk(id_a, cb.src, ca.dst, ca.q)
    chunks[id_b] = Chunk(id_b, ca.src, cb.dst, cb.q)
    return Plan(chunks, [list(route) for route in plan.routes], plan.truck_ids)


MOVES = (_move_relocate, _move_swap, _move_reverse, _move_split, _move_merge, _move_resource)


def propose_move(plan: Plan, problem: Problem, rng: random.Random):
    order = list(MOVES)
    rng.shuffle(order)
    for move in order:
        candidate = move(plan, problem, rng)
        if candidate is not None:
            return candidate
    return None
