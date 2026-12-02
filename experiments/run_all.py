"""One-command reproduction of the benchmark tables and supporting experiments."""

import argparse
import subprocess
import sys
import time
from pathlib import Path

from common import REPO_ROOT


def run(command):
    print("+", " ".join(str(item) for item in command), flush=True)
    started = time.perf_counter()
    subprocess.run([str(item) for item in command], cwd=REPO_ROOT, check=True)
    print(f"  ({time.perf_counter() - started:.1f}s)", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true",
                        help="also run ablation, trade-off, stress and optimality reference")
    parser.add_argument("--fast", action="store_true", help="use reduced SA budgets")
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)
    python = sys.executable
    processes = str(max(1, args.processes))
    fast = ["--fast"] if args.fast else []

    main_command = [python, "-m", "scooter.cli", "batch",
                    "--output", "out/results.csv", "--processes", processes]
    if args.limit:
        main_command += ["--limit", str(args.limit)]
    main_command += fast
    run(main_command)
    run([python, "experiments/baseline_explicit.py", "--processes", processes,
         "--output", "out/baseline_explicit.csv"])
    if args.all:
        run([python, "experiments/ablation.py", "--processes", processes, "--step", "5"]
            + fast)
        run([python, "experiments/tradeoff.py", "--processes", processes, "--step", "5"]
            + fast)
        run([python, "experiments/stress.py", "--processes", processes, "--limit", "30"]
            + fast)
        run([python, "experiments/optimal_ref.py", "--processes", processes, "--step", "5",
             "--limit", "66"])
    run([python, "experiments/plots.py"])
    if args.all and not args.limit and not args.fast:
        run([python, "experiments/report_results.py"])
    else:
        print("Skipping docs/RESULTS.md generation (requires a full, non-fast --all run).")
    print("done -> out/results.csv, out/baseline_explicit.csv, out/*.md, out/plots/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
