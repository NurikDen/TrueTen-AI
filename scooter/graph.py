"""Weighted directed road graph with closures and all-pairs matrices."""

import heapq
import math
from dataclasses import dataclass
from typing import Iterable

POLICIES = ("shortest", "fastest", "composite")
MU = 0.05
MAX_SPEED_KMH = 43.75


@dataclass(frozen=True, slots=True)
class Edge:
    id: str
    source: str
    target: str
    km: float
    minutes: float


@dataclass
class Matrices:
    policy: str
    nodes: list[str]
    index: dict[str, int]
    dist_km: list[list[float]]
    time_min: list[list[float]]
    parents: list[list[str | None]]
    edge_from: dict[str, str]

    def reachable(self, source: str, target: str) -> bool:
        return self.parents[self.index[source]][self.index[target]] is not None or source == target

    def km(self, source: str, target: str) -> float:
        return self.dist_km[self.index[source]][self.index[target]]

    def minutes(self, source: str, target: str) -> float:
        return self.time_min[self.index[source]][self.index[target]]

    def path(self, source: str, target: str) -> list[str] | None:
        if source == target:
            return []
        si, ti = self.index[source], self.index[target]
        parents = self.parents[si]
        if parents[ti] is None:
            return None
        route = []
        node_index = ti
        while node_index != si:
            edge_id = parents[node_index]
            if edge_id is None:
                return None
            route.append(edge_id)
            node_index = self.index[self.edge_from[edge_id]]
        route.reverse()
        return route


class Graph:
    def __init__(self, case):
        self.case = case
        self.period = case["period"]
        self.nodes = [node["id"] for node in case["nodes"]]
        self.node_index = {node: i for i, node in enumerate(self.nodes)}
        coords = {}
        for node in case["nodes"]:
            if "x_km" in node and "y_km" in node:
                coords[node["id"]] = (float(node["x_km"]), float(node["y_km"]))
        self.coords = coords
        self.edges: dict[str, Edge] = {}
        self.outgoing: dict[str, list[Edge]] = {node: [] for node in self.nodes}
        self.edge_source: dict[str, str] = {}
        max_speed = 0.0
        for raw in case["edges"]:
            edge = Edge(
                id=raw["id"],
                source=raw["from"],
                target=raw["to"],
                km=float(raw["distance_km"]),
                minutes=float(raw["travel_minutes"][self.period]),
            )
            self.edges[edge.id] = edge
            self.edge_source[edge.id] = edge.source
            self.outgoing.setdefault(edge.source, []).append(edge)
            if edge.minutes > 0:
                max_speed = max(max_speed, edge.km / edge.minutes * 60.0)
        self.max_speed = max(max_speed, MAX_SPEED_KMH)
        self.closed: set[str] = set()
        self._matrices: dict[str, Matrices] = {}

    def copy_without_closures(self) -> "Graph":
        clone = Graph(self.case)
        return clone

    def close(self, edge_ids: Iterable[str]) -> None:
        changed = False
        for edge_id in edge_ids:
            if edge_id in self.edges and edge_id not in self.closed:
                self.closed.add(edge_id)
                changed = True
        if changed:
            self._matrices.clear()

    def is_open(self, edge_id: str) -> bool:
        return edge_id in self.edges and edge_id not in self.closed

    def out_edges(self, node: str) -> list[Edge]:
        return [edge for edge in self.outgoing.get(node, ()) if edge.id not in self.closed]

    def heuristic(self, policy: str, target: str):
        coords = self.coords
        if target not in coords:
            return lambda node: 0.0 if policy == "composite" else (0.0, 0.0)
        tx, ty = coords[target]
        speed = self.max_speed if self.max_speed > 0 else MAX_SPEED_KMH

        def h(node: str):
            if node not in coords:
                return 0.0 if policy == "composite" else (0.0, 0.0)
            nx, ny = coords[node]
            km = math.hypot(nx - tx, ny - ty)
            minutes = km / speed * 60.0
            if policy == "shortest":
                return (km, minutes)
            if policy == "fastest":
                return (minutes, km)
            return km + MU * minutes

        return h

    def matrices(self, policy: str = "shortest") -> Matrices:
        if policy not in POLICIES:
            raise ValueError(f"unknown policy {policy}")
        cached = self._matrices.get(policy)
        if cached is not None:
            return cached
        n = len(self.nodes)
        dist = [[math.inf] * n for _ in range(n)]
        time = [[math.inf] * n for _ in range(n)]
        parents: list[list[str | None]] = [[None] * n for _ in range(n)]
        for si, source in enumerate(self.nodes):
            row_dist, row_time, row_parents = self._row(source, policy)
            dist[si] = row_dist
            time[si] = row_time
            parents[si] = row_parents
        result = Matrices(policy, list(self.nodes), dict(self.node_index), dist, time, parents, dict(self.edge_source))
        self._matrices[policy] = result
        return result

    def _row(self, source: str, policy: str):
        n = len(self.nodes)
        dist = [math.inf] * n
        time = [math.inf] * n
        parents: list[str | None] = [None] * n
        si = self.node_index[source]
        dist[si] = 0.0
        time[si] = 0.0
        counter = 0
        heap = [(self._key(0.0, 0.0, policy), counter, source)]
        best_key = {source: heap[0][0]}
        while heap:
            key, _, node = heapq.heappop(heap)
            if best_key.get(node) != key:
                continue
            edge_list = self.outgoing.get(node, ())
            for edge in edge_list:
                if edge.id in self.closed:
                    continue
                nd = dist[self.node_index[node]] + edge.km
                nt = time[self.node_index[node]] + edge.minutes
                nkey = self._key(nd, nt, policy)
                target_index = self.node_index[edge.target]
                sentinel = math.inf if policy == "composite" else (math.inf, math.inf)
                if nkey < best_key.get(edge.target, sentinel):
                    best_key[edge.target] = nkey
                    dist[target_index] = nd
                    time[target_index] = nt
                    parents[target_index] = edge.id
                    counter += 1
                    heapq.heappush(heap, (nkey, counter, edge.target))
        return dist, time, parents

    @staticmethod
    def _key(km: float, minutes: float, policy: str):
        if policy == "shortest":
            return (km, minutes)
        if policy == "fastest":
            return (minutes, km)
        return km + MU * minutes

    def path(self, source: str, target: str, policy: str = "shortest") -> list[str] | None:
        return self.matrices(policy).path(source, target)

    def leg(self, source: str, target: str, policy: str = "shortest"):
        matrices = self.matrices(policy)
        path = matrices.path(source, target)
        if path is None:
            return None
        return path, matrices.km(source, target), matrices.minutes(source, target)

    def largest_station_distance(self) -> float:
        matrices = self.matrices("shortest")
        finite = [d for row in matrices.dist_km for d in row if math.isfinite(d)]
        return max(finite) if finite else 0.0
