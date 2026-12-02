"""Command line entry points for solving, batch runs, validation and demos."""

import argparse
import csv
import json
import math
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

from .config import BASELINE_CSV, BENCH_ROOT, CASES_DIR, REPO_ROOT, case_path
from .export import save_outputs
from .model import load_case
from .planner import BUDGETS, budget_for
from .sim import Simulation
from .validate import official_evaluate


def _solve_case_object(case, budget=None, use_sa=True, scale=1.0, fast=False,
                       theta=0.2, seed_salt="", lam=0.01):
    if budget is None:
        budget = budget_for(case.get("difficulty", "unknown"), fast=fast, scale=scale)
    simulation = Simulation(case, budget_s=budget, seed_salt=seed_salt, use_sa=use_sa,
                            theta=theta, lam=lam)
    simulation.run_to_end()
    solution = simulation.solution()
    reroutes = simulation.reroute_log()
    evaluation = official_evaluate(case, solution)
    return solution, reroutes, evaluation, simulation


def command_solve(args) -> int:
    case = load_case(args.case)
    started = time.perf_counter()
    try:
        solution, reroutes, evaluation, simulation = _solve_case_object(
            case, budget=args.budget, use_sa=not args.no_sa, scale=args.budget_scale,
            fast=args.fast, theta=args.theta, seed_salt=args.seed, lam=args.lam)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    runtime_ms = (time.perf_counter() - started) * 1000.0
    outputs = save_outputs(args.output, case, solution, reroutes, evaluation)
    summary = {
        "case_id": case["id"],
        "solution": str(outputs["solution"]),
        "reroutes": str(outputs["reroutes"]),
        "report": str(outputs["report"]),
        "runtime_ms": round(runtime_ms, 2),
        "sim_tier_counts": simulation.tier_counts,
        "sim_metrics": {key: simulation.metrics()[key]
                        for key in ("distance_km", "makespan_minutes", "complete")},
    }
    print(json.dumps(summary, indent=2))
    print(json.dumps(evaluation, indent=2))
    return 0 if evaluation.get("complete") else 2


def _batch_worker(item):
    case_path_value, budget, lam = item
    case = load_case(case_path_value)
    started = time.perf_counter()
    row = {
        "case_id": case["id"], "difficulty": case.get("difficulty"), "period": case["period"],
        "method": "solver", "complete": False, "unmet_target": None,
        "distance_km": None, "makespan_minutes": None, "reroute_count": 0,
        "runtime_ms": None, "error": "",
    }
    try:
        solution, reroutes, evaluation, simulation = _solve_case_object(
            case, budget=budget, use_sa=True, theta=0.2, seed_salt="batch", lam=lam)
        row.update({
            "complete": evaluation["complete"],
            "unmet_target": evaluation["unmet_target"],
            "distance_km": evaluation["distance_km"],
            "makespan_minutes": evaluation["makespan_minutes"],
            "reroute_count": len(reroutes.get("reroutes", [])),
        })
        row["tier1"] = simulation.tier_counts.get("tier1", 0)
        row["tier2"] = simulation.tier_counts.get("tier2", 0)
        row["tier3"] = simulation.tier_counts.get("tier3", 0)
        if not evaluation["complete"]:
            row["error"] = "incomplete"
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    row["runtime_ms"] = (time.perf_counter() - started) * 1000.0
    return row


def command_batch(args) -> int:
    if args.cases:
        paths = [Path(item) for item in args.cases]
    else:
        paths = sorted(CASES_DIR.glob("*.json"))
    if args.limit:
        paths = paths[:args.limit]
    scale = 0.2 if args.fast else args.scale
    tasks = []
    for path in paths:
        case = load_case(path)
        tasks.append((str(path), budget_for(case.get("difficulty", "unknown"),
                                            scale=scale), args.lam))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["case_id", "difficulty", "period", "method", "complete", "unmet_target",
              "distance_km", "makespan_minutes", "reroute_count", "tier1", "tier2",
              "tier3", "runtime_ms", "error"]
    started = time.perf_counter()
    rows = []
    if args.processes and args.processes > 1:
        with mp.Pool(args.processes) as pool:
            for row in pool.imap_unordered(_batch_worker, tasks):
                rows.append(row)
                print(row["case_id"], row["error"] or "ok", flush=True)
    else:
        for task in tasks:
            row = _batch_worker(task)
            rows.append(row)
            print(row["case_id"], row["error"] or "ok", flush=True)
    rows.sort(key=lambda row: row["case_id"])
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    failures = sum(1 for row in rows if row["error"])
    print(f"{len(rows)} cases, {failures} failures, {time.perf_counter() - started:.1f}s -> {output}")
    return 0 if failures == 0 else 2


def command_validate(args) -> int:
    case = load_case(args.case)
    solution = json.loads(Path(args.solution).read_text(encoding="utf-8"))
    try:
        result = official_evaluate(case, solution)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result.get("complete") else 2


def command_demo(args) -> int:
    case = load_case(args.case)
    simulation = Simulation(case, budget_s=args.budget or BUDGETS.get(case.get("difficulty"), 0.5),
                            seed_salt="demo", use_sa=True)
    blocks = []
    if args.block:
        for chunk in args.block.split(","):
            minute_text, edge_id = chunk.split(":", 1)
            blocks.append((float(minute_text), edge_id.strip()))
    for minute, edge_id in blocks:
        simulation.advance_to(minute)
        simulation.inject_event(minute, [edge_id])
    simulation.run_to_end()
    solution = simulation.solution()
    reroutes = simulation.reroute_log()
    live_case = dict(case)
    extra = [{"at_minute": minute, "edge_ids": [edge_id]} for minute, edge_id in blocks]
    live_case["events"] = list(case.get("events", [])) + extra
    evaluation = official_evaluate(live_case, solution)
    outputs = save_outputs(args.output, case, solution, reroutes, evaluation)
    print(json.dumps({"outputs": {key: str(value) for key, value in outputs.items()},
                      "evaluation": evaluation, "tier_counts": simulation.tier_counts}, indent=2))
    return 0 if evaluation.get("complete") else 2


def command_live(args) -> int:
    from .live.server import LiveController, create_server

    controller = LiveController(args.case, speed=args.speed, budget=args.budget,
                                seed=args.seed)
    server = create_server(controller, args.host, args.port)
    host, port = server.server_address[:2]
    print(f"live demo: http://{host}:{port}/ (case={controller.case['id']})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scooter")
    sub = parser.add_subparsers(dest="command", required=True)

    solve = sub.add_parser("solve", help="Solve one benchmark case")
    solve.add_argument("case", type=Path)
    solve.add_argument("-o", "--output", type=Path, required=True)
    solve.add_argument("--budget", type=float, default=None)
    solve.add_argument("--budget-scale", type=float, default=1.0)
    solve.add_argument("--no-sa", action="store_true")
    solve.add_argument("--fast", action="store_true")
    solve.add_argument("--theta", type=float, default=0.2)
    solve.add_argument("--lambda", dest="lam", type=float, default=0.01)
    solve.add_argument("--seed", type=str, default="")
    solve.set_defaults(func=command_solve)

    batch = sub.add_parser("batch", help="Solve a set of cases")
    batch.add_argument("--cases", nargs="*", default=None)
    batch.add_argument("--output", type=Path, default=REPO_ROOT / "out" / "results.csv")
    batch.add_argument("--limit", type=int, default=None)
    batch.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    batch.add_argument("--fast", action="store_true")
    batch.add_argument("--scale", type=float, default=1.0)
    batch.add_argument("--lambda", dest="lam", type=float, default=0.01)
    batch.set_defaults(func=command_batch)

    validate = sub.add_parser("validate", help="Validate a solution with the official evaluator")
    validate.add_argument("case", type=Path)
    validate.add_argument("solution", type=Path)
    validate.set_defaults(func=command_validate)

    demo = sub.add_parser("demo", help="Scripted road-blocking demonstration")
    demo.add_argument("case", type=Path)
    demo.add_argument("-o", "--output", type=Path, required=True)
    demo.add_argument("--block", default="")
    demo.add_argument("--budget", type=float, default=None)
    demo.set_defaults(func=command_demo)

    live = sub.add_parser("live", help="Live road-blocking demo server")
    live.add_argument("--case", required=True)
    live.add_argument("--port", type=int, default=8000)
    live.add_argument("--host", default="127.0.0.1")
    live.add_argument("--speed", type=float, default=10.0)
    live.add_argument("--budget", type=float, default=None)
    live.add_argument("--seed", default="live")
    live.set_defaults(func=command_live)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
