"""Path configuration for the benchmark archive and generated artifacts."""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

_default_bench = REPO_ROOT / "additional files" / "benchmarks_v2" / "benchmarks_v2"
if not _default_bench.is_dir():
    _default_bench = REPO_ROOT / "benchmarks_v2"
BENCH_ROOT = Path(os.environ.get("SCOOTER_BENCH", str(_default_bench))).resolve()
CASES_DIR = BENCH_ROOT / "cases"
REFERENCE_DIR = BENCH_ROOT / "reference"
BASELINE_CSV = BENCH_ROOT / "results" / "baseline.csv"
SOLUTIONS_DIR = BENCH_ROOT / "results" / "solutions"
BENCHMARK_PY = BENCH_ROOT / "benchmark.py"
VISUALIZER = REPO_ROOT / "additional files" / "vizualizator.html"
OUT_DIR = REPO_ROOT / "out"


def case_path(case_id: str) -> Path:
    return CASES_DIR / f"{case_id}.json"


def reference_path(case_id: str) -> Path:
    return REFERENCE_DIR / f"{case_id}.json"
