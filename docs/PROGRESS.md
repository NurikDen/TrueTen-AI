# Progress Log

Environment: Windows, PowerShell, Python 3.14.3 via `py -3`. Benchmark archive is read-only under `additional files/benchmarks_v2/benchmarks_v2`; the visualizer archive is read-only under `additional files/`.

## Phase 0 — Recon

- Located benchmark archive, manifest, cases, reference cases, baseline CSV, saved greedy solutions, evaluator, generator, and tests.
- Read `benchmark.py`: `evaluate(case, solution)` replays vans in time order; closures apply at `at_minute <= minute + 1e-9` before an edge entry; a van already on an edge completes it; explicit `edge_ids` are checked for connectivity, closure status, and deadline; solution schema is strict.
- Ran the official example and tests:
  - `py -3 "additional files\benchmarks_v2\benchmarks_v2\benchmark.py" evaluate "additional files\benchmarks_v2\benchmarks_v2\cases\edge_closure_detour.json" "additional files\benchmarks_v2\benchmarks_v2\results\example_solution.json"`
  - `py -3 -m unittest discover -s "additional files\benchmarks_v2\benchmarks_v2" -p "test_*.py" -v` → 12 tests OK.
- Created package skeleton, `.gitignore` with `out/`, and decision log.
- Gate 0: pass. Evaluator and official tests ran; semantics documented.

## Phase 1 — Graph, routing, validator

- Implemented `model.py` with event-free `PlannerView`, `graph.py` with closure-aware matrices, `routing.py` with Dijkstra/A* and three policies, `validate.py` with official and independent checks.
- Tests cover Dijkstra vs A*, edge-wise admissibility on all cases, closures, unreachable pairs, reference-case `h=0`, and policy dominance.
- Gate 1: pass. All routing tests green; admissibility checked over the benchmark.

## Phase 2 — Vertical slice

- Implemented imbalance/chunking, cheapest insertion, greedy-like start, event simulator, explicit edge export, CLI solve/batch.
- Added Tier 1 A* path repair so static plans are valid under closures.
- Initial batch reached 1000/1000 complete with explicit `edge_ids` in the full run.
- Gate 2: pass. Official evaluator accepted all cases; sampled differential checks matched.

## Phase 3 — Optimisation

- Added SA moves (relocate, swap, reverse/segment, split, merge, resource), per-route cost caching, seeded RNG, and best-so-far safeguard.
- Fixed a Tier 2 heap bug: after residual re-planning, only the triggering van was scheduled; idle vans assigned new work never ran. Rebuilding the heap for all unfinished vans made four cases complete (`easy_daytime_s67`, `easy_evening_s37`, `hard_daytime_s40`, `medium_night_s45`).
- Replaced wall-clock cutoffs with deterministic iteration budgets (easy 12,000, medium 22,000, hard 20,000; `--fast` scales by 0.2) so the same seed produces the same plan. Runtime is measured separately.
- Final full run (`out/results.csv`): 1000/1000 complete, 0 unmet targets, 0 Tier 3, 0 errors. Means:
  - easy 8.88 km / 15.71 min vs 18.39 / 24.99 baseline;
  - medium 31.13 / 42.05 vs 71.80 / 61.83;
  - hard 72.46 / 77.35 vs 216.46 / 112.10.
- `easy_daytime_s11`: 7.82 km / 11.13 min, below the 18.15 km target.
- Gate 3: pass. Mean distance below baseline in every tier; per-case never worse than the explicit baseline; 1000/1000 complete.

## Phase 4 — Ablation

- Implemented A0/A0e/A1/A2/A3/A4.
- Ran 200-case subset (67/66/66) with 8 processes: 1,200 runs, 0 errors.
- Biggest gain is A2 (transport plan + insertion): easy 10.28, medium 31.47, hard 72.69 km. A3 improves easy to 8.76 and medium to 30.78; A4 is nearly neutral on this closure set.
- Gate 4: pass. Table and plot are in `docs/RESULTS.md` and `out/ablation.csv` / `out/plots/ablation.svg`.

## Phase 5 — Optimality reference

- Implemented offline min-cost-flow assignment lower bound and Held-Karp two-van routing bound; best-known is min(10x SA, submitted solver).
- Ran 66 easy cases: mean gap to lower bound 102.92%, median 90.68%, max 332.64%; mean gap to best-known 3.56%, median 0.00%, max 36.06%.
- Gate 5: pass with caveat. The lower bound is valid but weak; the best-known is heuristic, not an optimum. Non-course min-cost flow is offline only and not in the shipped path.

## Phase 6 — Dynamic re-planning

- Implemented Tiers 0–3, residual builder, reroute sidecar log, `inject_event`, `advance_to`, and live state.
- Added no-look-ahead tests and seven simulator/replan edge cases: minute-0 closure, simultaneous closures, closure during traversal, cut edge, closures after finish, two vans, expensive detour.
- Full run dynamic counts: 46 Tier 1, 37 Tier 2, 0 Tier 3, 46 reroutes; official evaluator accepted all 1,000 solutions.
- Stress: 30 hard cases with extra closures, 30/30 complete, 1 Tier 2 at 148.0 ms in the latest run.
- Gate 6: pass with a latency caveat: only one Tier 2 sample in the stress run, so p95 is not well estimated. No closed-edge entry was reported by the official evaluator.

## Phase 7 — Live demo

- Implemented `scooter/live/server.py` and `index.html` using only the standard library.
- Verified manually on `hard_daytime_s11`: stepping to minute 1 and blocking `n029_n030` / `n030_n029` produced a reroute; final solution 78.56 km / 40.82 min, complete, accepted by the official evaluator.
- Added `tests/test_live_api.py`: starts the server in a thread, posts `/block`, checks a reroute record, downloads the solution, appends injected events to a copy of the case, and validates through the official evaluator.
- Opened the supplied visualizer in headless Chrome and loaded a solved easy case plus a hard scripted-demo case, each with its separate reroute sidecar. It displayed complete results, correct distance, rounded makespan, zero unmet targets, and the expected hard-case reroute count.
- Gate 7: API/end-to-end pass. Representative visualizer inputs and reroute markers are verified; no screenshot/pixel assertion is part of the test suite.

## Phase 8 — Full evaluation

- Ran `py -3 experiments\run_all.py --all --processes 8`:
  - main batch 174.1 s wall, 1000/1000 complete, 0 errors, 0 unmet targets;
  - baseline explicit 1,000 rows, all complete; makespans match the published baseline exactly, while 15 explicit-path distances differ by at most 0.34 km (the tier means still round to the same 2 decimals);
  - ablation 1,200 runs, 0 errors;
  - trade-off 1,200 runs, 0 errors;
  - stress 30/30, 0 errors; the single Tier 2 latency sample was 148.0 ms;
  - optimal reference 66 cases;
  - plots generated.
- Changed `Simulation.metrics()` to return official final-solution metrics after completion and added `execution_metrics()` for the actual clock/path, resolving the differential mismatch while documenting the five known execution/replay differences.
- Fresh corrected output CSVs report easy/medium/hard/edge means of 8.84/15.55, 31.10/41.97, 72.43/77.33, and 2.80/5.78 (km/min); all 1,000 benchmark rows are complete.
- Added exact paired sign tests and automatic `docs/RESULTS.md` generation. Full non-fast `run_all.py --all` runs now publish the report.
- Gate 8: pass. Benchmark outputs and generated metrics are verified against the CSVs and report.

## Phase 9 — Documentation

- Wrote `README.md`, `ARCHITECTURE.md`, `docs/EXPLAIN.md`, `docs/RESULTS.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`, `docs/DEMO.md`, `docs/SLIDES.md`, and `Makefile`; `docs/ARCHITECTURE.md` links to the canonical root guide.
- Added example outputs under `out/examples/` for one easy, one medium, and one hard case.
- The README now uses the delivered archive paths and covers setup, solve/validate/batch usage, benchmark commands, visualizer file selection, and the live demo. The root architecture guide documents module contracts, algorithms, simulation/replanning, endpoints, and experiments.
- Gate 9: documentation content pass. Repository cleanliness/commit/tag requirements remain unmet because the project worktree was already entirely untracked.

## Test status

`py -3 -m unittest discover -s tests -v`: **33 tests, all passing**. Benchmark archive tests: **12 tests, all passing**.

## Open limitations

- The lower bound is weak; the best-known gap is not optimality proof.
- Tier 2 stress latency has only one sample.
- Five full-run cases have execution metrics different from final-solution metrics because deadhead/idle time cannot be encoded in the stop-only schema; official metrics are reported and this is documented.
- No automated visual browser screenshot/pixel test; representative visualizer inputs were checked in headless Chrome.
- The stress Tier 2 latency sample is 426.5 ms in the latest stress run; p95 is not statistically robust with only one Tier 2 event.
- The Git worktree was initially entirely untracked and remains unmanaged until a release commit is created.

## Final verification — residual-map fix and full rerun

- Added residual-plan chunk-map preservation in `scooter/sim.py`: the annealed plan's own chunk definitions are installed, rather than the stale residual problem map.
- Rechecked the six cases that exposed the bug: 6/6 complete, 0 failures.
- Rechecked the known Tier 2 subset: 4/4 complete, 0 failures.
- Fresh full run: `1000 cases, 0 failures, 151.0s -> out/results.csv`.
- Baseline explicit replay: `1000 cases, 0 failures`.
- Ablation: `1200 runs, 0 errors`.
- Trade-off: `1200 runs, 0 errors`.
- Stress: `30/30 complete, 0 errors, 1 Tier 2 re-plan`.
- Optimal reference: 66 cases.
- `docs/RESULTS.md` regenerated from final CSVs.
