"""Stress test: add extra road closures to hard cases and measure re-planning."""

import argparse
import copy
import hashlib
import json
import multiprocessing as mp
import random
import time
from pathlib import Path

from common import (REPO_ROOT, budget_for, entries_until, load_entry, percentile, run_solver,
                    write_csv)
from scooter.validate import official_module


def add_closures(case, count, rng):
    horizon = float(case["deadline_minutes"])
    existing = {edge_id for event in case.get("events", []) for edge_id in event["edge_ids"]}
    candidates = [edge["id"] for edge in case["edges"] if edge["id"] not in existing]
    rng.shuffle(candidates)
    events = []
    for index in range(min(count, len(candidates))):
        minute = round(rng.uniform(2.0, max(3.0, horizon - 10.0)), 1)
        event = {"at_minute": minute, "edge_ids": [candidates[index]]}
        if index % 2 == 0 and index + 1 < len(candidates):
            event["edge_ids"].append(candidates[index + 1])
        events.append(event)
    case["events"] = list(case.get("events", [])) + events
    official_module().validate_case(case)
    return events


def worker(item):
    entry, fast, extra = item
    case = load_entry(entry)
    seed = int(hashlib.sha256(f"{case['id']}:stress".encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    started = time.perf_counter()
    row = {
        "case_id": case["id"], "difficulty": case.get("difficulty"),
        "extra_closures": 0, "complete": False, "unmet_target": None,
        "distance_km": None, "makespan_minutes": None, "tier1": 0, "tier2": 0, "tier3": 0,
        "replan_count": 0, "replan_p50_ms": None, "replan_max_ms": None,
        "runtime_ms": None, "error": "",
    }
    try:
        stressed = copy.deepcopy(case)
        events = add_closures(stressed, extra, rng)
        row["extra_closures"] = sum(len(event["edge_ids"]) for event in events)
        budget = budget_for(case.get("difficulty", "unknown"), fast=fast)
        evaluation, simulation = run_solver(stressed, budget, use_sa=True, tier2_enabled=True,
                                            seed_salt="stress")
        replans = simulation.replan_ms
        row.update({
            "complete": evaluation["complete"],
            "unmet_target": evaluation["unmet_target"],
            "distance_km": evaluation["distance_km"],
            "makespan_minutes": evaluation["makespan_minutes"],
            "tier1": simulation.tier_counts["tier1"],
            "tier2": simulation.tier_counts["tier2"],
            "tier3": simulation.tier_counts["tier3"],
            "replan_count": len(replans),
            "replan_p50_ms": percentile(replans, 0.5) if replans else None,
            "replan_max_ms": max(replans) if replans else None,
            "replan_ms_json": json.dumps(replans),
        })
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    row["runtime_ms"] = (time.perf_counter() - started) * 1000.0
    return row


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO_ROOT / "out" / "stress.csv"))
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--step", type=int, default=9)
    parser.add_argument("--extra", type=int, default=4)
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args(argv)

    hard = [entry for entry in entries_until() if entry["difficulty"] == "hard"][::args.step]
    hard = hard[:args.limit]
    tasks = [(entry, args.fast, args.extra) for entry in hard]
    rows = []
    if args.processes and args.processes > 1:
        with mp.Pool(args.processes) as pool:
            for row in pool.imap_unordered(worker, tasks, chunksize=1):
                rows.append(row)
    else:
        for task in tasks:
            rows.append(worker(task))
    rows.sort(key=lambda row: row["case_id"])
    fields = ["case_id", "difficulty", "extra_closures", "complete", "unmet_target",
              "distance_km", "makespan_minutes", "tier1", "tier2", "tier3", "replan_count",
              "replan_p50_ms", "replan_max_ms", "replan_ms_json", "runtime_ms", "error"]
    write_csv(args.output, rows, fields)

    replans = []
    for row in rows:
        if row.get("replan_ms_json"):
            replans.extend(json.loads(row["replan_ms_json"]))
    complete = sum(1 for row in rows if row["complete"] and not row["error"])
    failures = len(rows) - complete
    lines = [
        f"- cases: {len(rows)}",
        f"- complete: {complete}/{len(rows)} ({100.0 * complete / max(1, len(rows)):.1f}%)",
        f"- failures: {failures}",
        f"- tier1 events: {sum(row['tier1'] for row in rows)}",
        f"- tier2 re-plans: {sum(row['tier2'] for row in rows)}",
        f"- tier3 fallbacks: {sum(row['tier3'] for row in rows)}",
        f"- re-plan latency (n={len(replans)}): p50={percentile(replans, 0.5):.1f} ms, "
        f"p95={percentile(replans, 0.95):.1f} ms, max={max(replans) if replans else 0.0:.1f} ms",
        f"- errors: {sum(1 for row in rows if row['error'])}",
    ]
    summary = "\n".join(lines)
    (REPO_ROOT / "out" / "stress.md").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    print(f"-> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
