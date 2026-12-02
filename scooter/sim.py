"""Event-driven simulator with closure-aware re-planning."""

import heapq
import time as clock

from .config import BENCH_ROOT
from .graph import Graph
from .model import planner_view, station_nodes
from .planner import (Event, Plan, Problem, decode_stops, plan_metrics, solve_plan,
                      Stop, validate_plan)
from .replan import THETA, build_residual, reroute_record

EPS = 1e-9


class Simulation:
    def __init__(self, case, plan: Plan | None = None, problem: Problem | None = None,
                 budget_s: float = 0.0, seed_salt: str = "", use_sa: bool = True,
                 theta: float = THETA, allowed_policies=("shortest", "fastest"),
                 lam: float = 0.01, tier2_enabled: bool = True):
        self.case = case
        self.view = planner_view(case)
        self.graph = Graph(self.view)
        self.deadline = float(case["deadline_minutes"])
        self.budget_s = budget_s
        self.seed_salt = seed_salt
        self.use_sa = use_sa
        self.theta = theta
        self.allowed_policies = allowed_policies
        self.tier2_enabled = tier2_enabled
        self.capacity = int(case["trucks"][0]["capacity"]) if case["trucks"] else 10
        if plan is None or problem is None:
            self.plan, self.problem, self.stats = solve_plan(
                self.view, self.graph, budget_s=budget_s, seed_salt=seed_salt, use_sa=use_sa,
                eps=lam)
        else:
            self.plan, self.problem = plan, problem
            self.stats = {}
        self.plan_start = self.plan.copy()
        self.station_node = station_nodes(self.view)
        self.stock = {station["id"]: int(station["available"]) for station in case["stations"]}
        self.events = sorted((dict(event) for event in case.get("events", [])),
                             key=lambda event: (event["at_minute"], tuple(event["edge_ids"])))
        self.next_event = 0
        self.closed: set[str] = set()
        self.reroutes: list[dict] = []
        self.tier_counts = {"tier0": 0, "tier1": 0, "tier2": 0, "tier3": 0}
        self.replan_ms: list[float] = []
        self.replan_count = 0
        self.time = 0.0
        self.picked: set[int] = set()
        self.delivered: set[int] = set()
        self.picked_by: dict[int, str] = {}
        self.states: dict[str, dict] = {}
        self.heap: list[tuple[float, str]] = []
        self._init_states()
        self._init_heap()

    def _init_states(self) -> None:
        for van, truck in enumerate(self.case["trucks"]):
            tid = truck["id"]
            events = list(self.plan.routes[van]) if van < len(self.plan.routes) else []
            state = {
                "truck_id": tid,
                "index": van,
                "node": truck["start_node_id"],
                "time": 0.0,
                "ready_time": 0.0,
                "load": int(truck["initial_load"]),
                "events": events,
                "path": None,
                "target_station": None,
                "target_node": None,
                "leg_edges": [],
                "leg_km": 0.0,
                "leg_min": 0.0,
                "distance": 0.0,
                "visits": [],
                "traversals": [],
                "in_edge": None,
                "finished": not events,
                "unserved": [],
                "tier2_attempts": 0,
            }
            self.states[tid] = state

    def _init_heap(self) -> None:
        for tid, state in self.states.items():
            if not state["finished"]:
                heapq.heappush(self.heap, (0.0, tid))

    def _apply_closures(self, minute: float) -> None:
        applied = False
        while self.next_event < len(self.events):
            event = self.events[self.next_event]
            if event["at_minute"] > minute + EPS:
                break
            self.graph.close(event["edge_ids"])
            self.closed.update(event["edge_ids"])
            self.next_event += 1
            applied = True
        if applied:
            self.tier_counts["tier0"] += 1

    def _path_valid(self, state: dict) -> bool:
        path = state["path"]
        if path is None:
            return False
        node = state["node"]
        for edge_id in path:
            edge = self.graph.edges.get(edge_id)
            if edge is None or edge.source != node or not self.graph.is_open(edge_id):
                return False
            node = edge.target
        return node == state["target_node"]

    def _execute_event(self, tid: str, event: Event, minute: float) -> None:
        state = self.states[tid]
        chunk = self.plan.chunks[event.chunk_id]
        station = chunk.src if event.kind == "P" else chunk.dst
        quantity = chunk.q
        if event.kind == "P":
            if event.chunk_id in self.picked or event.chunk_id in self.delivered:
                raise ValueError(f"{tid}: chunk {event.chunk_id} picked twice")
            if quantity > self.stock[station] + EPS:
                raise ValueError(f"{tid}: insufficient stock at {station}")
            self.stock[station] -= quantity
            state["load"] += quantity
            self.picked.add(event.chunk_id)
            self.picked_by[event.chunk_id] = tid
        else:
            if event.chunk_id not in self.picked or event.chunk_id in self.delivered:
                raise ValueError(f"{tid}: delivered without pickup at {station}")
            if quantity > state["load"] + EPS:
                raise ValueError(f"{tid}: insufficient load at {station}")
            state["load"] -= quantity
            self.stock[station] += quantity
            self.delivered.add(event.chunk_id)
        if state["load"] > self.capacity + EPS:
            raise ValueError(f"{tid}: capacity exceeded")
        state["events"].pop(0)
        state["time"] = minute
        if state["visits"] and state["visits"][-1]["station_id"] == station and not state["leg_edges"]:
            visit = state["visits"][-1]
            visit["pickup"] += quantity if event.kind == "P" else 0
            visit["drop"] += quantity if event.kind == "D" else 0
            visit["load_after"] = state["load"]
            visit["at_minute"] = minute
            visit["cumulative_min"] = minute
        else:
            state["visits"].append({
                "station_id": station,
                "pickup": quantity if event.kind == "P" else 0,
                "drop": quantity if event.kind == "D" else 0,
                "at_minute": minute,
                "load_after": state["load"],
                "edge_ids": list(state["leg_edges"]),
                "leg_km": state["leg_km"],
                "leg_min": state["leg_min"],
                "cumulative_km": state["distance"],
                "cumulative_min": minute,
            })
        state["leg_edges"] = []
        state["leg_km"] = 0.0
        state["leg_min"] = 0.0
        state["path"] = None
        state["target_station"] = None
        state["target_node"] = None

    def _drop_unserved(self, tid: str) -> None:
        state = self.states[tid]
        state["unserved"] = []
        for event in state["events"]:
            chunk = self.plan.chunks[event.chunk_id]
            state["unserved"].append(chunk.src if event.kind == "P" else chunk.dst)
        state["events"] = []
        state["finished"] = True
        state["path"] = None

    def _choose_path(self, state: dict, target_node: str, minute: float, old_path):
        fallback = None
        for policy in self.allowed_policies:
            path = self.graph.path(state["node"], target_node, policy)
            if path is None:
                continue
            remaining = self.graph.matrices(policy).minutes(state["node"], target_node)
            if minute + remaining <= self.deadline + EPS:
                return path
            if fallback is None or remaining < fallback[0]:
                fallback = (remaining, path)
        return fallback[1] if fallback is not None else None

    def _tier2(self, tid: str, minute: float, reason: str) -> bool:
        state = self.states[tid]
        state["tier2_attempts"] += 1
        if state["tier2_attempts"] > 3:
            self._drop_unserved(tid)
            self.tier_counts["tier3"] += 1
            return False
        started = clock.perf_counter()
        replan_index = self.replan_count
        self.replan_count += 1
        remaining_ids = {cid for cid in self.plan.chunks if cid not in self.delivered}
        pre_picked = {cid for cid in remaining_ids if cid in self.picked}
        starts = []
        initial_routes = []
        for van, truck in enumerate(self.case["trucks"]):
            vid = truck["id"]
            other = self.states[vid]
            if other["finished"]:
                starts.append((other["node"], minute, other["load"]))
                initial_routes.append([])
                continue
            if other["in_edge"] is not None:
                node = other["in_edge"]["to"]
                ready = other["in_edge"]["arrive"]
            else:
                node = other["node"]
                ready = minute
            starts.append((node, ready, other["load"]))
            suffix = [event for event in other["events"]
                      if event.chunk_id in remaining_ids]
            seen = set()
            for event in suffix:
                if event.kind == "D" and event.chunk_id in pre_picked:
                    seen.add(event.chunk_id)
            for cid in sorted(pre_picked):
                if cid not in seen and self.picked_by.get(cid) == vid:
                    suffix.append(Event(cid, "D"))
            initial_routes.append(suffix)
        chunks = [self.plan.chunks[cid] for cid in sorted(remaining_ids)]
        residual_budget = 0.0
        if self.use_sa and self.budget_s > 0:
            residual_budget = min(1.0, max(0.3, self.budget_s * 0.15))
        try:
            plan, problem, method = build_residual(
                self.view, self.graph, chunks, starts, pre_picked, initial_routes,
                budget_s=residual_budget,
                seed_salt=f"{self.seed_salt}:tier2:{replan_index}",
            )
            tier = 2 if method == "insertion" else 3
        except Exception:
            self._drop_unserved(tid)
            self.tier_counts["tier3"] += 1
            return False
        self.replan_ms.append((clock.perf_counter() - started) * 1000.0)
        if reason == "detour":
            self.tier_counts["tier2"] += 1
        else:
            self.tier_counts["tier2"] += 1 if tier == 2 else 0
            if tier == 3:
                self.tier_counts["tier3"] += 1
        problem.chunks = dict(plan.chunks)
        self.plan = Plan(dict(plan.chunks), [list(route) for route in plan.routes],
                         list(problem.truck_ids))
        self.problem = problem
        attempts = {vid: self.states[vid]["tier2_attempts"] for vid in self.states}
        for van, truck in enumerate(self.case["trucks"]):
            vid = truck["id"]
            other = self.states[vid]
            other["events"] = list(self.plan.routes[van]) if van < len(self.plan.routes) else []
            other["path"] = None
            other["target_station"] = None
            other["target_node"] = None
            other["unserved"] = []
            if vid != tid:
                other["tier2_attempts"] = 0
            if not other["events"] and other["in_edge"] is None and other["load"] == 0:
                other["finished"] = True
            elif other["events"] or other["in_edge"] is not None or other["load"] > 0:
                other["finished"] = False
        self.states[tid]["tier2_attempts"] = attempts[tid]
        self.heap = []
        for vid, other in self.states.items():
            if other["finished"]:
                continue
            if other["in_edge"] is not None:
                heapq.heappush(self.heap, (other["in_edge"]["arrive"], vid))
            else:
                heapq.heappush(self.heap, (minute, vid))
        return True

    def _process(self, minute: float, tid: str) -> None:
        state = self.states[tid]
        if state["finished"]:
            return
        self.time = max(self.time, minute)
        self._apply_closures(minute)
        state["time"] = minute
        state["ready_time"] = minute
        state["in_edge"] = None
        while True:
            if not state["events"]:
                state["finished"] = True
                state["path"] = None
                return
            event = state["events"][0]
            chunk = self.plan.chunks[event.chunk_id]
            station = chunk.src if event.kind == "P" else chunk.dst
            target_node = self.station_node[station]
            if state["node"] == target_node:
                self._execute_event(tid, event, minute)
                continue
            if not self._path_valid(state):
                old_path = list(state["path"]) if state["path"] else []
                new_path = self._choose_path(state, target_node, minute, old_path)
                if new_path is None:
                    if self.tier2_enabled and self._tier2(tid, minute, "unreachable"):
                        return
                    self._drop_unserved(tid)
                    return
                closed_hit = sorted(set(old_path) & self.graph.closed)
                if closed_hit and new_path != old_path:
                    self.reroutes.append(reroute_record(
                        minute, tid, state["node"], station, closed_hit, old_path, new_path))
                    self.tier_counts["tier1"] += 1
                if old_path and new_path:
                    edge_map = self.graph.edges
                    old_km = sum(edge_map[eid].km for eid in old_path if eid in edge_map)
                    new_km = sum(edge_map[eid].km for eid in new_path if eid in edge_map)
                    if (self.tier2_enabled and old_km > 1e-9
                            and new_km > (1.0 + self.theta) * old_km):
                        if self._tier2(tid, minute, "detour"):
                            return
                state["path"] = new_path
                state["target_station"] = station
                state["target_node"] = target_node
                if not new_path:
                    continue
            if not state["path"]:
                self._execute_event(tid, event, minute)
                continue
            edge_id = state["path"][0]
            edge = self.graph.edges.get(edge_id)
            if edge is None or edge.source != state["node"] or not self.graph.is_open(edge_id):
                state["path"] = None
                continue
            arrival = minute + edge.minutes
            if arrival > self.deadline + EPS:
                fast = self._choose_path(state, target_node, minute, state["path"])
                if fast is not None and fast != state["path"]:
                    state["path"] = fast
                    continue
                self._drop_unserved(tid)
                return
            state["distance"] += edge.km
            state["leg_edges"].append(edge_id)
            state["leg_km"] += edge.km
            state["leg_min"] += edge.minutes
            state["traversals"].append({
                "edge_id": edge_id, "depart_minute": minute, "arrive_minute": arrival})
            state["path"] = state["path"][1:]
            state["node"] = edge.target
            state["ready_time"] = arrival
            state["time"] = arrival
            state["in_edge"] = {
                "edge_id": edge_id, "from": edge.source, "to": edge.target,
                "depart": minute, "arrive": arrival,
            }
            heapq.heappush(self.heap, (arrival, tid))
            return

    def run_to_end(self) -> None:
        while self.heap:
            minute, tid = heapq.heappop(self.heap)
            self._process(minute, tid)
        self.time = max((state["time"] for state in self.states.values()), default=0.0)

    def advance_to(self, target: float) -> None:
        while self.heap and self.heap[0][0] <= target + EPS:
            minute, tid = heapq.heappop(self.heap)
            self._process(minute, tid)
        self._apply_closures(target)
        self.time = max(self.time, target)

    def inject_event(self, at_minute: float, edge_ids: list[str]) -> None:
        event = {"at_minute": float(at_minute), "edge_ids": list(edge_ids)}
        self.events.append(event)
        self.events.sort(key=lambda item: (item["at_minute"], tuple(item["edge_ids"])))
        if at_minute <= self.time + EPS:
            self.graph.close(edge_ids)
            self.closed.update(edge_ids)
            self.next_event = 0
            while (self.next_event < len(self.events)
                   and self.events[self.next_event]["at_minute"] <= self.time + EPS):
                self.next_event += 1
        else:
            while (self.next_event < len(self.events)
                   and self.events[self.next_event]["at_minute"] <= self.time + EPS):
                self.next_event += 1

    def solution(self) -> dict:
        routes = []
        for truck in self.case["trucks"]:
            state = self.states[truck["id"]]
            if not state["visits"]:
                continue
            stops = []
            for visit in state["visits"]:
                stop = {"station_id": visit["station_id"], "pickup": int(visit["pickup"]),
                        "drop": int(visit["drop"]), "edge_ids": list(visit["edge_ids"])}
                stops.append(stop)
            routes.append({"truck_id": truck["id"], "stops": stops})
        return {"routes": routes}

    def reroute_log(self) -> dict:
        return {"reroutes": list(self.reroutes)}

    def execution_metrics(self) -> dict:
        """Metrics of the actual event-driven execution (includes any deadhead)."""
        distance = sum(state["distance"] for state in self.states.values())
        makespan = max((state["time"] for state in self.states.values()), default=0.0)
        unmet = sum(max(0, int(station["target"]) - self.stock[station["id"]])
                    for station in self.case["stations"])
        complete = (unmet == 0
                    and not any(state["unserved"] for state in self.states.values())
                    and all(abs(state["load"]) < EPS for state in self.states.values()))
        return {"distance_km": distance, "makespan_minutes": makespan, "complete": complete,
                "unmet_target": unmet, "tier_counts": dict(self.tier_counts),
                "reroute_count": len(self.reroutes), "replan_ms": list(self.replan_ms)}

    def metrics(self) -> dict:
        """Metrics of the emitted solution, as scored by the official evaluator.

        After the simulation is finished the official evaluator is authoritative:
        a Tier-2 suffix may discard a partially driven prefix, and deadhead cannot
        be represented by the stop-only solution schema. The actual simulated
        clock/path is still available through execution_metrics().
        """
        execution = self.execution_metrics()
        if not all(state["finished"] for state in self.states.values()):
            return execution
        try:
            from .validate import official_evaluate
            result = official_evaluate(self.case, self.solution())
        except Exception:
            return execution
        return {
            "distance_km": result["distance_km"],
            "makespan_minutes": result["makespan_minutes"],
            "complete": result["complete"],
            "unmet_target": result["unmet_target"],
            "tier_counts": dict(self.tier_counts),
            "reroute_count": len(self.reroutes),
            "replan_ms": list(self.replan_ms),
            "execution_distance_km": execution["distance_km"],
            "execution_makespan_minutes": execution["makespan_minutes"],
        }

    def state(self) -> dict:
        vans = []
        for truck in self.case["trucks"]:
            state = self.states[truck["id"]]
            stops = []
            for event in state["events"]:
                chunk = self.plan.chunks[event.chunk_id]
                station = chunk.src if event.kind == "P" else chunk.dst
                stops.append({"station_id": station, "kind": event.kind,
                              "pickup": chunk.q if event.kind == "P" else 0,
                              "drop": chunk.q if event.kind == "D" else 0})
            vans.append({
                "truck_id": truck["id"],
                "node_id": state["node"],
                "load": state["load"],
                "time": state["time"],
                "distance_km": state["distance"],
                "in_edge": state["in_edge"],
                "planned_stops": stops,
                "finished": state["finished"],
            })
        return {
            "time": self.time,
            "vans": vans,
            "closed_edges": sorted(self.closed),
            "reroutes": list(self.reroutes),
            "metrics": self.execution_metrics(),
            "stock": dict(self.stock),
        }
