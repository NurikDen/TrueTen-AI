"""Shared helpers for the experiment scripts."""

import csv
import json
import math
import sys
from collections import deque
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scooter.config import BASELINE_CSV, BENCH_ROOT, CASES_DIR, REFERENCE_DIR, SOLUTIONS_DIR
from scooter.graph import Graph
from scooter.model import load_case, planner_view
from scooter.planner import Chunk, Event, Plan, build_problem, budget_for
from scooter.sim import Simulation
from scooter.validate import official_evaluate


def manifest_entries():
    return json.loads((BENCH_ROOT / "manifest.json").read_text(encoding="utf-8-sig"))["cases"]


def entries_until(limit=None, step=1):
    entries = manifest_entries()[::step]
    entries.sort(key=lambda entry: entry["id"])
    return entries[:limit] if limit else entries


def case_path(entry):
    return BENCH_ROOT / entry["file"]


def load_entry(entry):
    return load_case(case_path(entry))


def greedy_solution_path(case_id):
    return SOLUTIONS_DIR / f"{case_id}.greedy.json"


def load_greedy_solution(case_id):
    return json.loads(greedy_solution_path(case_id).read_text(encoding="utf-8"))


def chunks_from_stops(case, stop_solution):
    """Turn a stop-only solution into explicit pickup/delivery chunks and events."""
    view = planner_view(case)
    graph = Graph(view)
    chunks = {}
    routes = []
    stop_events = []
    next_id = 0
    for route in stop_solution["routes"]:
        open_pickups = deque()
        route_stop_events = []
        for stop in route.get("stops", []):
            station = stop["station_id"]
            events = []
            pickup = int(stop.get("pickup", 0))
            drop = int(stop.get("drop", 0))
            if pickup:
                open_pickups.append([station, pickup, events])
            while drop > 0:
                if not open_pickups:
                    raise ValueError(f"{case['id']}: drop at {station} without pickup")
                source, quantity, pickup_events = open_pickups[0]
                taken = min(drop, quantity)
                chunk_id = next_id
                next_id += 1
                chunks[chunk_id] = Chunk(chunk_id, source, station, taken)
                pickup_events.append(Event(chunk_id, "P"))
                events.append(Event(chunk_id, "D"))
                drop -= taken
                quantity -= taken
                if quantity:
                    open_pickups[0][1] = quantity
                else:
                    open_pickups.popleft()
            route_stop_events.append(events)
        if open_pickups:
            raise ValueError(f"{case['id']}: pickup without drop")
        routes.append([event for events in route_stop_events for event in events])
    problem = build_problem(view, graph, chunks=list(chunks.values()))
    return Plan(chunks, routes, [truck["id"] for truck in case["trucks"]]), problem


def run_greedy_policy(case, policy="fastest", theta=1e9):
    solution_stops = load_greedy_solution(case["id"])
    plan, problem = chunks_from_stops(case, solution_stops)
    simulation = Simulation(case, plan=plan, problem=problem, budget_s=0.0, use_sa=False,
                            theta=theta, allowed_policies=(policy,), tier2_enabled=False)
    simulation.run_to_end()
    evaluation = official_evaluate(case, simulation.solution())
    return evaluation, simulation


def run_solver(case, budget_s, use_sa=True, lam=0.01, tier2_enabled=True, seed_salt="",
               theta=0.2, allowed_policies=("shortest", "fastest")):
    simulation = Simulation(case, budget_s=budget_s, seed_salt=seed_salt, use_sa=use_sa,
                            theta=theta, allowed_policies=allowed_policies, lam=lam,
                            tier2_enabled=tier2_enabled)
    simulation.run_to_end()
    evaluation = official_evaluate(case, simulation.solution())
    return evaluation, simulation


def baseline_rows():
    rows = list(csv.DictReader(BASELINE_CSV.open(encoding="utf-8-sig")))
    return {row["case_id"]: row for row in rows if row["method"] == "greedy"}


def write_csv(path, rows, fields):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    return list(csv.DictReader(Path(path).open(encoding="utf-8")))


def percentile(values, fraction):
    if not values:
        return 0.0
    values = sorted(values)
    index = min(len(values) - 1, max(0, int(round(fraction * (len(values) - 1)))))
    return values[index]


def numeric_mean(values):
    values = [value for value in values if value is not None and math.isfinite(float(value))]
    return sum(values) / len(values) if values else 0.0
