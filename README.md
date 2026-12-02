# Scooter Rebalancing Prototype

A Python prototype for planning and simulating shared-scooter rebalancing. It builds capacity-feasible van routes, uses explicit road paths, reacts to closures, validates results with the supplied benchmark evaluator, and includes a browser visualizer and a live road-blocking demo.

The benchmark archive and visualizer are included under `additional files/`. Treat them as read-only. The solver uses only the Python standard library; no package installation or network access is required.

## Install and quick start

Use Python 3.10 or later. Run commands from the repository root.

```powershell
py -3 --version
py -3 -m scooter.cli --help
py -3 -m scooter.cli solve "additional files\benchmarks_v2\benchmarks_v2\cases\easy_daytime_s11.json" -o "out\easy_daytime_s11.json"
```

The solve command writes:

- `out\easy_daytime_s11.json` — the official solution format, with explicit `edge_ids`.
- `out\easy_daytime_s11.json.reroutes.json` — reroute events, kept separate from the solution.
- `out\easy_daytime_s11.json.report.md` — the allocation plan, per-van route sheets, and evaluator metrics.

Validate a solution independently:

```powershell
py -3 -m scooter.cli validate "additional files\benchmarks_v2\benchmarks_v2\cases\easy_daytime_s11.json" "out\easy_daytime_s11.json"
```

The command prints the official evaluator result and returns a non-zero exit code for an invalid or incomplete solution. On the delivered environment, `easy_daytime_s11` evaluates to **complete**, **7.82 km**, and **11.13 minutes**.

No `pip install` step is needed. The project is run directly as a Python module from the repository root. The case archive defaults to `additional files\benchmarks_v2\benchmarks_v2`; if you move it, set `SCOOTER_BENCH` to the benchmark root directory.

Linux/macOS users can replace `py -3` with `python3` and use `/` in paths.

## Usage

### Solve one case

```powershell
py -3 -m scooter.cli solve "additional files\benchmarks_v2\benchmarks_v2\cases\medium_night_s45.json" -o "out\medium_night_s45.json"
```

Useful options:

```powershell
py -3 -m scooter.cli solve CASE.json -o out\solution.json --fast
py -3 -m scooter.cli solve CASE.json -o out\tradeoff.json --lambda 0.05
py -3 -m scooter.cli solve CASE.json -o out\custom.json --seed presentation --budget 1.0
py -3 -m scooter.cli solve CASE.json -o out\no_sa.json --no-sa
```

`--fast` reduces the fixed search-iteration budget. `--lambda L` selects the objective `distance_km + L * makespan_minutes` (default `0.01`). The default seed is deterministic from the case ID; `--seed` adds a reproducible salt. The default objective prioritizes feasibility/completeness, then total distance, then makespan.

### Batch solve

```powershell
py -3 -m scooter.cli batch --output out\batch.csv --processes 8
py -3 -m scooter.cli batch --output out\batch_fast.csv --processes 8 --fast
py -3 -m scooter.cli batch --cases CASE_A.json CASE_B.json --output out\selected.csv --processes 2
```

Each row records completeness, unmet targets, distance, makespan, runtime, re-planning counts, and any error. The default batch uses the full published set: 331 easy, 330 medium, 330 hard, and 9 reference cases.

### Validate an existing solution

```powershell
py -3 -m scooter.cli validate CASE.json out\solution.json
```

The official format is deliberately strict: the root contains only `routes`; each route has only `truck_id` and `stops`; each stop has a station ID, integer `pickup`/`drop`, and an explicit `edge_ids` list. At a stop, drop happens before pickup. Reroute data belongs in the sidecar file, never in the solution JSON.

### Live and scripted road blocking

Start the live server and open the printed URL (normally `http://127.0.0.1:8000/`):

```powershell
py -3 -m scooter.cli live --case hard_daytime_s11 --port 8000
```

The canvas lets you step or play the simulation and click a road to block both directions. The server exposes state and solution endpoints, and records reroutes as closures arrive.

For a reproducible, non-interactive demo:

```powershell
py -3 -m scooter.cli demo "additional files\benchmarks_v2\benchmarks_v2\cases\hard_daytime_s11.json" -o "out\demo\hard_daytime_s11.json" --block "1:n029_n030,1:n030_n029"
```

The demo validates against a copy of the case with those injected closures. It writes the solution, reroute sidecar, and report under `out\demo\`. See [`docs/DEMO.md`](docs/DEMO.md) for the presentation script and validation details.

## Run the benchmark

Run the solver against every published case and validate each emitted solution with the official evaluator:

```powershell
py -3 -m scooter.cli batch --output out\results.csv --processes 8
```

To reproduce the results, baseline reconstruction, ablations, trade-off study, stress cases, offline reference, and plots:

```powershell
py -3 experiments\run_all.py --all --processes 8
```

The full experiment command takes several minutes. `--fast` uses a reduced search budget for development. It writes CSVs, summaries, and plots under `out\`. Existing benchmark inputs, reference solutions, and published baseline files are not modified.
The complete, non-fast `--all` run also regenerates [`docs/RESULTS.md`](docs/RESULTS.md), including exact paired sign-test statistics. Limited or fast runs skip that publication step.

Run the project tests and the benchmark archive's own tests separately:

```powershell
py -3 -m unittest discover -s tests -v
py -3 -m unittest discover -s "additional files\benchmarks_v2\benchmarks_v2" -p "test_*.py" -v
```

See [`docs/RESULTS.md`](docs/RESULTS.md) for the last recorded full-run metrics, methodology, ablations, limitations, and reproduction commands.

## Show a solution in the visualizer

The supplied visualizer is `additional files\vizualizator.html`; its usage and file-format reference is [`additional files/VIZUALIZATOR_GUIDE.md`](additional%20files/VIZUALIZATOR_GUIDE.md). It runs locally in a browser and does not solve a case itself.

1. Generate a solution and its sidecar:

   ```powershell
   py -3 -m scooter.cli solve "additional files\benchmarks_v2\benchmarks_v2\cases\easy_daytime_s11.json" -o "out\easy_daytime_s11.json"
   ```

2. Open the visualizer:

   ```powershell
   Start-Process (Resolve-Path "additional files\vizualizator.html")
   ```

3. In the visualizer, load these three files using the **Case JSON**, **Solution JSON**, and optional **Reroute log** controls:
   - `additional files\benchmarks_v2\benchmarks_v2\cases\easy_daytime_s11.json`
   - `out\easy_daytime_s11.json`
   - `out\easy_daytime_s11.json.reroutes.json`

The result panel should show a complete solution, 0 unmet targets, and **7.82 km**. The official evaluator reports **11.13 minutes**; the visualizer formats makespan to one decimal place and therefore displays **11.1 min**. Press **Start** to animate the vans. The route sheets and map use the supplied explicit paths.

For a reroute-marker example, generate the scripted hard-case demo above, then load the hard case, `out\demo\hard_daytime_s11.json`, and its `.reroutes.json` sidecar. The visualizer shows the reroute marker and validates the displayed plan against the selected case. If you also want the runtime-injected edge itself shown as closed in the map, use a copy of the case JSON with the injected closure added to its `events`; keep the published benchmark case unchanged.

## What the project does

1. Computes station supply and demand and constructs a capacity-limited transport plan.
2. Assigns pickup/delivery work to vans and improves route order with seeded local search / simulated annealing.
3. Routes on a weighted directed graph, materializing the actual edge IDs for every leg.
4. Simulates events in time order; closes roads when revealed and repairs or replans affected routes.
5. Exports a benchmark-compatible solution, reroute log, and human-readable report.

The planner receives an event-free `PlannerView`; it cannot inspect future closures. The simulator reveals closures at their event times. Dijkstra, A*, greedy construction, insertion, and local search are in the shipped solving path. The min-cost-flow reference is confined to offline experiments; it is not used by the solver.

## Results snapshot

Recorded full-run means from [`docs/RESULTS.md`](docs/RESULTS.md), all scored by the official evaluator with explicit paths:

| Tier | Cases | Complete | Mean distance: solver / greedy | Mean makespan: solver / greedy |
|---|---:|---:|---:|---:|
| Easy | 331 | 331/331 | 8.84 / 18.39 km | 15.55 / 24.99 min |
| Medium | 330 | 330/330 | 31.10 / 71.80 km | 41.97 / 61.83 min |
| Hard | 330 | 330/330 | 72.43 / 216.46 km | 77.33 / 112.10 min |
| Reference | 9 | 9/9 | 2.80 / 2.96 km | 5.78 / 5.33 min |

greedy is used as a baseline heuristic. On the published 1,000 scenarios it builds complete feasible solutions within the deadline. It has no guarantee of minimal total distance. Comparison with greedy shows improvement over a baseline; it does not prove optimality.

## Documentation

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — end-to-end system architecture, data contracts, algorithms, simulation, and experiment pipeline.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — objective and implementation choices.
- [`docs/EXPLAIN.md`](docs/EXPLAIN.md) — module explanations and presentation Q&A.
- [`docs/RESULTS.md`](docs/RESULTS.md) — measured benchmark and experiment results.
- [`docs/DEMO.md`](docs/DEMO.md) — live demo instructions.
- [`docs/PROGRESS.md`](docs/PROGRESS.md) — phase and validation log.

## Limitations

- Greedy comparisons and the offline best-known reference do not establish global optimality.
- The min-cost-flow lower bound is intentionally relaxed and weak; it is not called in the shipped solver.
- A Tier 2 re-plan can make simulator execution metrics differ slightly from replay metrics because a stop-only solution cannot encode an already-driven prefix or van idle time. Published results use the official evaluator.
- Stress-test Tier 2 latency has few samples; its p95 estimate is not statistically robust.
- The paired sign test is a baseline comparison, not an optimality guarantee.
- Browser behavior is manually/headlessly verified for representative inputs, but the project test suite has no automated screenshot or pixel-level assertion.

## AI assistance

Parts of the implementation, tests, experiment scripts, and documentation were generated with LLM assistance and reviewed using the project tests and official evaluator. The supplied benchmark archive and visualizer are course materials and remain unmodified.
