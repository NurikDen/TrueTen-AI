import json
import sys
from pathlib import Path

from scooter.config import BENCH_ROOT, CASES_DIR

if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from generate import edge_cases, make_case, plan, reference_case, stop  # noqa: E402


def manifest_entries():
    return json.loads((BENCH_ROOT / "manifest.json").read_text(encoding="utf-8-sig"))["cases"]


def sample_entries(count=30, difficulty=None):
    entries = manifest_entries()
    if difficulty:
        entries = [entry for entry in entries if entry["difficulty"] == difficulty]
    step = max(1, len(entries) // count)
    return entries[::step][:count]


def load_entry(entry):
    return json.loads((BENCH_ROOT / entry["file"]).read_text(encoding="utf-8-sig"))


def load_case_by_id(case_id):
    return json.loads((CASES_DIR / f"{case_id}.json").read_text(encoding="utf-8-sig"))
