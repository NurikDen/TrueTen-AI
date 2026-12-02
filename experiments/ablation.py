"""Component ablation A0-A4 on a development subset (every fifth case)."""

import argparse
import multiprocessing as mp
import statistics as stats
import sys
import time
from collections import defaultdict
from pathlib import Path

from common import (REPO_ROOT, baseline_rows, budget_for, entries_until, load_entry,
                    run_greedy_policy, run_solver, write_csv)

METHODS = ("A0_published_greedy", "A0e_explicit_fastest", "A1_explicit_shortest",
           "A2_insertion", "A3_sa_tier1", "A4_sa_dynamic")


def worker(item):
    entry, method, fast = item
    case = load_entry(entry)
    started = time.perf_counter()
    row = {
        "case_id": case["id"], "difficulty": case.get("difficulty"), "period": case["period"],
        "method": method, "complete": False, "unmet_target": None,
        "distance_km": None, "makespan_minutes": None, "tier1": 0, "tier2": 0, "tier3": 0,
        "runtime_ms": None, "error": "",
    }
    try:
        if method == "A0_published_greedy":
            reference = baseline_rows().get(case["id"])
            if reference is None:
                raise ValueError("missing published baseline")
            row.update({
                "complete": reference["complete"] == "True",
                "unmet_target": int(reference["unmet_target"]),
                "distance_km": float(reference["distance_km"]),
                "makespan_minutes": float(reference["makespan_minutes"]),
            })
        elif method in ("A0e_explicit_fastest", "A1_explicit_shortest"):
            policy = "fastest" if method == "A0e_explicit_fastest" else "shortest"
            evaluation, simulation = run_greedy_policy(case, policy=policy)
            row.update({
                "complete": evaluation["complete"],
                "unmet_target": evaluation["unmet_target"],
                "distance_km": evaluation["distance_km"],
                "makespan_minutes": evaluation["makespan_minutes"],
                "tier1": simulation.tier_counts["tier1"],
                "tier2": simulation.tier_counts["tier2"],
                "tier3": simulation.tier_counts["tier3"],
            })
        else:
            budget = budget_for(case.get("difficulty", "unknown"), fast=fast)
            if method == "A2_insertion":
                evaluation, simulation = run_solver(
                    case, budget, use_sa=False, tier2_enabled=False, seed_salt="ablation")
            elif method == "A3_sa_tier1":
                evaluation, simulation = run_solver(
                    case, budget, use_sa=True, tier2_enabled=False, seed_salt="ablation")
            else:
                evaluation, simulation = run_solver(
                    case, budget, use_sa=True, tier2_enabled=True, seed_salt="ablation")
            row.update({
                "complete": evaluation["complete"],
                "unmet_target": evaluation["unmet_target"],
                "distance_km": evaluation["distance_km"],
                "makespan_minutes": evaluation["makespan_minutes"],
                "tier1": simulation.tier_counts["tier1"],
                "tier2": simulation.tier_counts["tier2"],
                "tier3": simulation.tier_counts["tier3"],
            })
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    row["runtime_ms"] = (time.perf_counter() - started) * 1000.0
    return row


def summarize(rows):
    grouped = defaultdict(list)
    for row in rows:
        if row["distance_km"] is None:
            continue
        grouped[(row["method"], row["difficulty"])].append(row)
    lines = ["| Method | Tier | n | complete | mean km | mean min |",
             "|---|---|---:|---:|---:|---:|"]
    for method in METHODS:
        for tier in ("easy", "medium", "hard"):
            group = grouped.get((method, tier), [])
            if not group:
                continue
            complete = sum(1 for row in group if row["complete"])
            mean_km = stats.mean(float(row["distance_km"]) for row in group)
            mean_min = stats.mean(float(row["makespan_minutes"]) for row in group)
            lines.append(f"| {method} | {tier} | {len(group)} | {complete}/{len(group)} | "
                         f"{mean_km:.2f} | {mean_min:.2f} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO_ROOT / "out" / "ablation.csv"))
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--step", type=int, default=5)
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args(argv)

    entries = entries_until(step=args.step)
    tasks = [(entry, method, args.fast) for entry in entries for method in METHODS]
    rows = []
    if args.processes and args.processes > 1:
        with mp.Pool(args.processes) as pool:
            for row in pool.imap_unordered(worker, tasks, chunksize=4):
                rows.append(row)
    else:
        for task in tasks:
            rows.append(worker(task))
    rows.sort(key=lambda row: (row["case_id"], row["method"]))
    fields = ["case_id", "difficulty", "period", "method", "complete", "unmet_target",
              "distance_km", "makespan_minutes", "tier1", "tier2", "tier3", "runtime_ms",
              "error"]
    write_csv(args.output, rows, fields)
    summary = summarize(rows)
    (REPO_ROOT / "out" / "ablation.md").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    failures = [row for row in rows if row["error"]]
    print(f"{len(rows)} runs, {len(failures)} errors -> {args.output}")
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
