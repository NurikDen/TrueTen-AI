"""Independent checks and a wrapper around the official benchmark evaluator."""

import importlib.util
import math
from functools import lru_cache

from .config import BENCHMARK_PY


@lru_cache(maxsize=1)
def official_module():
    spec = importlib.util.spec_from_file_location("scooter_benchmark_v2", BENCHMARK_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def official_evaluate(case, solution):
    return official_module().evaluate(case, solution)


def official_greedy(case):
    return official_module().greedy(case)


def summarize(result: dict) -> str:
    return (f"complete={result.get('complete')} unmet={result.get('unmet_target')} "
            f"distance_km={result.get('distance_km'):.2f} "
            f"makespan_minutes={result.get('makespan_minutes'):.2f}")


def independent_check(case, solution) -> list[str]:
    errors: list[str] = []
    if not isinstance(solution, dict) or set(solution) != {"routes"}:
        return ["solution root must contain only routes"]
    stations = {station["id"]: station for station in case["stations"]}
    trucks = {truck["id"]: truck for truck in case["trucks"]}
    seen_trucks = set()
    net: dict[str, int] = {sid: 0 for sid in stations}
    capacity = next(iter(trucks.values()))["capacity"] if trucks else 10
    for route in solution["routes"]:
        if not isinstance(route, dict) or set(route) != {"truck_id", "stops"}:
            errors.append("route must contain only truck_id and stops")
            continue
        tid = route["truck_id"]
        if tid not in trucks:
            errors.append(f"unknown truck {tid}")
            continue
        if tid in seen_trucks:
            errors.append(f"repeated truck {tid}")
        seen_trucks.add(tid)
        load = int(trucks[tid]["initial_load"])
        for stop in route["stops"]:
            if not isinstance(stop, dict) or set(stop) - {"station_id", "pickup", "drop", "edge_ids"}:
                errors.append("invalid stop fields")
                continue
            sid = stop.get("station_id")
            if sid not in stations:
                errors.append(f"unknown station {sid}")
                continue
            pickup = stop.get("pickup", 0)
            drop = stop.get("drop", 0)
            if type(pickup) is not int or pickup < 0 or type(drop) is not int or drop < 0:
                errors.append(f"non-integer quantities at {sid}")
                continue
            if drop > load:
                errors.append(f"{tid}: drop {drop} exceeds load {load} at {sid}")
            load = load - drop + pickup
            if load > capacity:
                errors.append(f"{tid}: capacity exceeded at {sid}")
            net[sid] += drop - pickup
    for sid, station in stations.items():
        final = station["available"] + net[sid]
        if final != station["target"]:
            errors.append(f"{sid}: final {final} != target {station['target']}")
    return errors


def check_complete(case, result) -> bool:
    return bool(result.get("complete")) and result.get("unmet_target", 1) == 0
