"""Offline optimality reference: an assignment lower bound on easy cases.

This is a lower bound, not an optimum.  Every station with a non-zero balance
must be visited by some van, and every visit has to be reached from a van start
or another visited station.  Relaxing capacity, precedence, time windows and
subtour elimination gives a rectangular assignment problem whose cost is a
valid lower bound on the total route distance.  Min-cost flow is used strictly
offline as a reference cross-check; the shipped solver does not use it.
"""

import argparse
import math
import multiprocessing as mp
import statistics as stats
from pathlib import Path

from common import (REPO_ROOT, budget_for, entries_until, load_entry, read_csv, run_solver,
                    write_csv)
from scooter.graph import Graph
from scooter.model import planner_view, station_nodes


class MinCostFlow:
    def __init__(self, count):
        self.graph = [[] for _ in range(count)]

    def add_edge(self, source, target, capacity, cost):
        self.graph[source].append([target, len(self.graph[target]), capacity, cost])
        self.graph[target].append([source, len(self.graph[source]) - 1, 0, -cost])

    def min_cost(self, source, sink, required):
        total_flow = 0
        total_cost = 0.0
        count = len(self.graph)
        while total_flow < required:
            distance = [math.inf] * count
            parent = [None] * count
            in_queue = [False] * count
            distance[source] = 0.0
            queue = [source]
            in_queue[source] = True
            while queue:
                node = queue.pop(0)
                in_queue[node] = False
                for index, edge in enumerate(self.graph[node]):
                    target, _, capacity, cost = edge
                    if capacity <= 0:
                        continue
                    candidate = distance[node] + cost
                    if candidate < distance[target] - 1e-12:
                        distance[target] = candidate
                        parent[target] = (node, index)
                        if not in_queue[target]:
                            queue.append(target)
                            in_queue[target] = True
            if not math.isfinite(distance[sink]):
                return math.inf
            push = required - total_flow
            node = sink
            while node != source:
                previous, index = parent[node]
                push = min(push, self.graph[previous][index][2])
                node = previous
            node = sink
            while node != source:
                previous, index = parent[node]
                edge = self.graph[previous][index]
                edge[2] -= push
                self.graph[node][edge[1]][2] += push
                node = previous
            total_flow += push
            total_cost += push * distance[sink]
        return total_cost


def held_karp_lower_bound(case):
    """Two-van routing bound: partition required stations between vans and
    solve a shortest open Hamiltonian path for each van (Held-Karp DP)."""
    if len(case["trucks"]) != 2:
        return 0.0
    graph = Graph(planner_view(case))
    matrices = graph.matrices("shortest")
    nodes = station_nodes(case)
    required = sorted(station["id"] for station in case["stations"]
                      if int(station["available"]) != int(station["target"]))
    count = len(required)
    if count == 0:
        return 0.0
    if count > 12:
        return 0.0
    node_list = [nodes[station] for station in required]
    full = (1 << count) - 1
    van_costs = []
    for truck in case["trucks"]:
        start = truck["start_node_id"]
        dp = [[math.inf] * count for _ in range(1 << count)]
        for index, node in enumerate(node_list):
            dp[1 << index][index] = matrices.km(start, node)
        for mask in range(1 << count):
            for last in range(count):
                current = dp[mask][last]
                if not math.isfinite(current):
                    continue
                for nxt in range(count):
                    if mask & (1 << nxt):
                        continue
                    distance = matrices.km(node_list[last], node_list[nxt])
                    candidate = current + distance
                    if candidate < dp[mask | (1 << nxt)][nxt]:
                        dp[mask | (1 << nxt)][nxt] = candidate
        van_costs.append([min(dp[mask]) if mask else 0.0 for mask in range(1 << count)])
    best = math.inf
    for mask in range(1 << count):
        cost = van_costs[0][mask] + van_costs[1][full ^ mask]
        if cost < best:
            best = cost
    return best


def assignment_lower_bound(case):
    graph = Graph(planner_view(case))
    matrices = graph.matrices("shortest")
    nodes = station_nodes(case)
    required = sorted(station["id"] for station in case["stations"]
                      if int(station["available"]) != int(station["target"]))
    if not required:
        return 0.0
    trucks = [truck["start_node_id"] for truck in case["trucks"]]
    out_nodes = [("start", index, node) for index, node in enumerate(trucks)]
    out_nodes += [("station", station, nodes[station]) for station in required]
    in_nodes = required
    source = 0
    out_start = 1
    in_start = out_start + len(out_nodes)
    sink = in_start + len(in_nodes)
    flow = MinCostFlow(sink + 1)
    for index in range(len(out_nodes)):
        flow.add_edge(source, out_start + index, 1, 0.0)
    for index, station in enumerate(in_nodes):
        flow.add_edge(in_start + index, sink, 1, 0.0)
    for out_index, (out_kind, out_id, source_node) in enumerate(out_nodes):
        for in_index, station in enumerate(in_nodes):
            if out_kind == "station" and out_id == station:
                continue
            distance = matrices.km(source_node, nodes[station])
            if math.isfinite(distance):
                flow.add_edge(out_start + out_index, in_start + in_index, 1, distance)
    return flow.min_cost(source, sink, len(required))


def reference_worker(entry):
    case = load_entry(entry)
    try:
        budget = budget_for(case.get("difficulty", "easy"), scale=10.0)
        evaluation, _ = run_solver(case, budget, use_sa=True, seed_salt="optimal_ref")
        return case["id"], evaluation["distance_km"], evaluation["complete"]
    except Exception:
        return case["id"], math.inf, False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO_ROOT / "out" / "optimal_ref.csv"))
    parser.add_argument("--results", default=str(REPO_ROOT / "out" / "results.csv"))
    parser.add_argument("--step", type=int, default=5)
    parser.add_argument("--limit", type=int, default=66)
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--skip-reference", action="store_true")
    args = parser.parse_args(argv)

    results = {row["case_id"]: row for row in read_csv(args.results)}
    entries = [entry for entry in entries_until() if entry["difficulty"] == "easy"]
    entries = entries[::args.step][:args.limit]
    references = {}
    if not args.skip_reference:
        if args.processes > 1:
            with mp.Pool(args.processes) as pool:
                references = {case_id: (distance, complete)
                              for case_id, distance, complete
                              in pool.imap_unordered(reference_worker, entries, chunksize=1)}
        else:
            references = {case_id: (distance, complete)
                          for case_id, distance, complete
                          in (reference_worker(entry) for entry in entries)}
    rows = []
    lb_gaps = []
    reference_gaps = []
    for entry in entries:
        case = load_entry(entry)
        lower_bound = max(assignment_lower_bound(case), held_karp_lower_bound(case))
        result = results.get(case["id"])
        if result is None:
            continue
        ours = float(result["distance_km"])
        gap = math.inf if not math.isfinite(lower_bound) or lower_bound <= 1e-9 else \
            (ours - lower_bound) / lower_bound * 100.0
        reference, reference_complete = references.get(case["id"], (None, False))
        best_known = ours
        if reference_complete and reference is not None and math.isfinite(reference):
            best_known = min(ours, reference)
        reference_gap = (ours - best_known) / best_known * 100.0 if best_known > 1e-9 else 0.0
        if math.isfinite(gap):
            lb_gaps.append(gap)
        if reference_complete:
            reference_gaps.append(reference_gap)
        rows.append({
            "case_id": case["id"], "stations": len(case["stations"]),
            "movable": sum(chunk for chunk in
                           (max(0, station["available"] - station["target"])
                            for station in case["stations"])),
            "ours_km": ours, "lower_bound_km": lower_bound, "lb_gap_pct": gap,
            "best_known_km": best_known, "best_known_gap_pct": reference_gap,
            "method": "routing_lower_bound_and_best_known_min_of_10x_sa_and_ours",
        })
    write_csv(args.output, rows, ["case_id", "stations", "movable", "ours_km",
                                  "lower_bound_km", "lb_gap_pct", "best_known_km",
                                  "best_known_gap_pct", "method"])
    lines = [f"- cases: {len(rows)}"]
    if lb_gaps:
        lines += [f"- mean gap to lower bound: {stats.mean(lb_gaps):.2f}%",
                  f"- median gap to lower bound: {stats.median(lb_gaps):.2f}%",
                  f"- max gap to lower bound: {max(lb_gaps):.2f}%"]
    if reference_gaps:
        lines += [f"- mean gap to best-known (min of 10x SA and ours): {stats.mean(reference_gaps):.2f}%",
                  f"- median gap to best-known (min of 10x SA and ours): {stats.median(reference_gaps):.2f}%",
                  f"- max gap to best-known (min of 10x SA and ours): {max(reference_gaps):.2f}%"]
    lines.append("- methods: two-van routing lower bound (capacity/time ignored) and "
                 "best-known = min(10x-budget SA, submitted solver); neither is a proof "
                 "of optimality")
    summary = "\n".join(lines)
    (REPO_ROOT / "out" / "optimal_ref.md").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    print(f"-> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
