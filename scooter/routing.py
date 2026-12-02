"""Dijkstra and A* helpers shared by planners and the simulator."""

import heapq
import math

from .graph import Edge, Graph, MU

_ZERO_EDGE = Edge("", "", "", 0.0, 0.0)


def shortest_cost(edge: Edge):
    return (edge.km, edge.minutes)


def fastest_cost(edge: Edge):
    return (edge.minutes, edge.km)


def composite_cost(edge: Edge):
    return edge.km + MU * edge.minutes


def cost_function(policy: str):
    return {"shortest": shortest_cost, "fastest": fastest_cost, "composite": composite_cost}[policy]


def _cost_bounds(cost_fn):
    sample = cost_fn(_ZERO_EDGE)
    if isinstance(sample, tuple):
        return (0, 0), (math.inf, math.inf)
    return 0.0, math.inf


def add_cost(left, right):
    if isinstance(left, tuple):
        return (left[0] + right[0], left[1] + right[1])
    return left + right


def dijkstra(graph: Graph, src: str, cost_fn):
    zero, inf = _cost_bounds(cost_fn)
    best = {src: zero}
    prev_edge: dict[str, str | None] = {src: None}
    counter = 0
    heap = [(zero, counter, src)]
    while heap:
        cost, _, node = heapq.heappop(heap)
        if cost != best.get(node):
            continue
        for edge in graph.out_edges(node):
            candidate = add_cost(cost, cost_fn(edge))
            if candidate < best.get(edge.target, inf):
                best[edge.target] = candidate
                prev_edge[edge.target] = edge.id
                counter += 1
                heapq.heappush(heap, (candidate, counter, edge.target))
    return best, prev_edge


def astar(graph: Graph, src: str, dst: str, cost_fn, h_fn):
    zero, inf = _cost_bounds(cost_fn)
    if src == dst:
        return zero, []
    best = {src: zero}
    prev_edge: dict[str, str | None] = {src: None}
    counter = 0
    heap = [(add_cost(zero, h_fn(src)), counter, src)]
    closed = set()
    while heap:
        _, _, node = heapq.heappop(heap)
        if node in closed:
            continue
        closed.add(node)
        if node == dst:
            route = []
            current = dst
            while current != src:
                edge_id = prev_edge[current]
                if edge_id is None:
                    return None
                route.append(edge_id)
                current = graph.edges[edge_id].source
            route.reverse()
            return best[dst], route
        for edge in graph.out_edges(node):
            candidate = add_cost(best[node], cost_fn(edge))
            if candidate < best.get(edge.target, inf):
                best[edge.target] = candidate
                prev_edge[edge.target] = edge.id
                counter += 1
                heapq.heappush(heap, (add_cost(candidate, h_fn(edge.target)), counter, edge.target))
    return None


def astar_path(graph: Graph, src: str, dst: str, policy: str = "shortest"):
    h_fn = graph.heuristic(policy, dst)
    result = astar(graph, src, dst, cost_function(policy), h_fn)
    if result is None:
        return None
    _, route = result
    matrices = graph.matrices(policy)
    return route, matrices.km(src, dst), matrices.minutes(src, dst)
