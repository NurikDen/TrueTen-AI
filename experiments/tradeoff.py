"""Distance / makespan trade-off sweep over the objective weight lambda."""

import argparse
import multiprocessing as mp
import statistics as stats
import time
from collections import defaultdict
from pathlib import Path

from common import (REPO_ROOT, budget_for, entries_until, load_entry, run_solver, write_csv)

LAMBDAS = (0.0, 0.005, 0.01, 0.05, 0.1, 0.5)


def worker(item):
    entry, lam, fast = item
    case = load_entry(entry)
    started = time.perf_counter()
    row = {
        "case_id": case["id"], "difficulty": case.get("difficulty"), "lambda": lam,
        "complete": False, "unmet_target": None, "distance_km": None,
        "makespan_minutes": None, "runtime_ms": None, "error": "",
    }
    try:
        budget = budget_for(case.get("difficulty", "unknown"), fast=fast)
        evaluation, _ = run_solver(case, budget, use_sa=True, lam=lam, tier2_enabled=True,
                                   seed_salt="tradeoff")
        row.update({
            "complete": evaluation["complete"],
            "unmet_target": evaluation["unmet_target"],
            "distance_km": evaluation["distance_km"],
            "makespan_minutes": evaluation["makespan_minutes"],
        })
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    row["runtime_ms"] = (time.perf_counter() - started) * 1000.0
    return row


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO_ROOT / "out" / "tradeoff.csv"))
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--step", type=int, default=5)
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args(argv)

    entries = entries_until(step=args.step)
    tasks = [(entry, lam, args.fast) for entry in entries for lam in LAMBDAS]
    rows = []
    if args.processes and args.processes > 1:
        with mp.Pool(args.processes) as pool:
            for row in pool.imap_unordered(worker, tasks, chunksize=4):
                rows.append(row)
    else:
        for task in tasks:
            rows.append(worker(task))
    rows.sort(key=lambda row: (row["case_id"], row["lambda"]))
    fields = ["case_id", "difficulty", "lambda", "complete", "unmet_target", "distance_km",
              "makespan_minutes", "runtime_ms", "error"]
    write_csv(args.output, rows, fields)

    grouped = defaultdict(list)
    for row in rows:
        if row["distance_km"] is not None and row["complete"]:
            grouped[row["lambda"]].append(row)
    lines = ["| lambda | n | complete | mean km | mean min |", "|---:|---:|---:|---:|---:|"]
    for lam in LAMBDAS:
        group = grouped.get(lam, [])
        if not group:
            continue
        lines.append(f"| {lam} | {len(group)} | {len(group)}/{len(entries)} | "
                     f"{stats.mean(float(r['distance_km']) for r in group):.2f} | "
                     f"{stats.mean(float(r['makespan_minutes']) for r in group):.2f} |")
    summary = "\n".join(lines)
    (REPO_ROOT / "out" / "tradeoff.md").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    errors = [row for row in rows if row["error"]]
    print(f"{len(rows)} runs, {len(errors)} errors -> {args.output}")
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
