"""Materialise the official greedy stop plan into an explicit-edge solution.

The published baseline is stop-plan-only and is evaluated with implicit fastest paths.
This script replays the same stops through our event simulator using the fastest policy,
which produces explicit ``edge_ids`` and matches the published metrics.
"""

import argparse
import csv
import multiprocessing as mp
import sys
import time
from pathlib import Path

from common import (REPO_ROOT, baseline_rows, entries_until, load_entry, run_greedy_policy,
                    write_csv)


def worker(item):
    entry, policy = item
    case = load_entry(entry)
    started = time.perf_counter()
    row = {
        "case_id": case["id"], "difficulty": case.get("difficulty"), "period": case["period"],
        "method": "greedy_explicit", "complete": False, "unmet_target": None,
        "distance_km": None, "makespan_minutes": None, "reroute_count": 0,
        "runtime_ms": None, "error": "",
    }
    try:
        evaluation, simulation = run_greedy_policy(case, policy=policy)
        row.update({
            "complete": evaluation["complete"],
            "unmet_target": evaluation["unmet_target"],
            "distance_km": evaluation["distance_km"],
            "makespan_minutes": evaluation["makespan_minutes"],
            "reroute_count": len(simulation.reroutes),
        })
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    row["runtime_ms"] = (time.perf_counter() - started) * 1000.0
    return row


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO_ROOT / "out" / "baseline_explicit.csv"))
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--policy", choices=("fastest", "shortest"), default="fastest")
    args = parser.parse_args(argv)

    entries = entries_until(limit=args.limit)
    tasks = [(entry, args.policy) for entry in entries]
    rows = []
    if args.processes and args.processes > 1:
        with mp.Pool(args.processes) as pool:
            for row in pool.imap_unordered(worker, tasks, chunksize=8):
                rows.append(row)
    else:
        for task in tasks:
            rows.append(worker(task))
    rows.sort(key=lambda row: row["case_id"])
    fields = ["case_id", "difficulty", "period", "method", "complete", "unmet_target",
              "distance_km", "makespan_minutes", "reroute_count", "runtime_ms", "error"]
    write_csv(args.output, rows, fields)
    failures = [row for row in rows if row["error"] or not row["complete"]]
    published = baseline_rows()
    differences = []
    for row in rows:
        reference = published.get(row["case_id"])
        if not reference or row["distance_km"] is None:
            continue
        differences.append(abs(float(row["distance_km"]) - float(reference["distance_km"])))
    print(f"{len(rows)} cases, {len(failures)} failures -> {args.output}")
    if differences:
        print(f"published greedy distance difference: max={max(differences):.4f} "
              f"mean={sum(differences)/len(differences):.6f}")
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
