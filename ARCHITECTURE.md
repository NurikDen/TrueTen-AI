# Project Architecture

This document describes the implemented scooter-rebalancing prototype from input loading through planning, closure-aware simulation, validation, export, and visual inspection. It is the canonical, detailed architecture reference; [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) points here.

## System context

The application accepts a benchmark case, plans the movement of scooters between stations, simulates vans travelling through a directed road graph, and exports a solution in the evaluator's JSON format. Road-closure events belong to the simulator, not the initial planning view. The official evaluator is the authority for solution validity and reported benchmark metrics.

```text
Case JSON
   |
   +--> model.load_case -------------------------> full case for simulation/evaluation
   |                                                  |
   +--> model.planner_view -> Graph -> Planner       |
                                  |                   |
                                  +--> initial Plan   |
                                                      v
                                       Simulation + closure events
                                          |                 |
                                          |                 +--> tiered re-planning
                                          v
                               solution + reroute sidecar
                                |                 |
                                v                 +--> HTML visualizer
                    official evaluator                 (browser replay)
                                |
                                v
                      report / CSV / metrics
```

The solver and live demonstration are standard-library Python. The shipped visualizer is a separate, read-only HTML file from the supplied materials. It evaluates uploaded cases and solutions in the browser; it does not call the Python solver.

## Repository map

```text
.
├── scooter/
│   ├── model.py
│   ├── config.py
│   ├── graph.py
│   ├── routing.py
│   ├── imbalance.py
│   ├── planner.py
│   ├── moves.py
│   ├── sim.py
│   ├── replan.py
│   ├── validate.py
│   ├── export.py
│   ├── cli.py
│   └── live/
│       ├── server.py
│       └── index.html
├── experiments/
│   ├── common.py
│   ├── baseline_explicit.py
│   ├── ablation.py
│   ├── tradeoff.py
│   ├── stress.py
│   ├── optimal_ref.py
│   ├── plots.py
│   ├── report_results.py
│   └── run_all.py
├── tests/
├── additional files/
│   ├── benchmarks_v2/benchmarks_v2/
│   ├── vizualizator.html
│   └── VIZUALIZATOR_GUIDE.md
├── docs/
└── out/                         # generated, ignored by Git
```

`scooter/config.py` resolves the benchmark archive and output roots. The checked-in default is `additional files/benchmarks_v2/benchmarks_v2`; `SCOOTER_BENCH` can point to another benchmark root. The benchmark archive and `additional files/vizualizator.html` are input/reference materials and must not be edited by the solver or experiment scripts.

## Core data contracts

### Input case

A case contains an ID, period, deadline, graph nodes, directed edges, stations, trucks, and closure events. Edges have a distance and travel time for each period. A station has its own ID and a `node_id`; solution stops must use station IDs, not node IDs. Vans begin with their input load and capacity.

The full case is retained by the simulator and validator. `model.PlannerView` copies only the planning fields into a slotted view; it has no `events` attribute and rejects access to `events`. This is the structural no-look-ahead boundary. The simulator owns the event list and applies closures when their event time is reached.

### Internal plan

- `Chunk(id, src, dst, q)` represents a positive quantity moving from a supply station to a demand station.
- A route is an ordered list of `Event(chunk_id, "P" | "D")` values.
- A `Plan` contains a chunk map and one event route per truck.
- A `Problem` contains starts, station-to-node mapping, capacity, deadline, graph matrices, and optional pre-picked chunks for residual planning.

Each ordinary chunk is picked up and delivered by the same van, with pickup before delivery. A residual chunk that has already been picked is bound to its current van and appears as delivery-only work. Route feasibility checks precedence, load bounds, capacity, reachability, and deadline.

### Exported solution

The official solution schema is exactly:

```json
{
  "routes": [
    {
      "truck_id": "v0",
      "stops": [
        {
          "station_id": "s005",
          "pickup": 6,
          "drop": 0,
          "edge_ids": ["n007_n006", "n006_n005"]
        }
      ]
    }
  ]
}
```

The root contains only `routes`; routes contain only `truck_id` and `stops`; stops contain only `station_id`, integer `pickup`, integer `drop`, and explicit `edge_ids`. A stop unloads before it loads. Same-node travel is encoded as an empty edge list. Reroutes are a separate `{"reroutes": [...]}` sidecar and are not part of the solution schema.

## Components and responsibilities

### Configuration and loading

- **`config.py`** defines repository, benchmark, case, reference, baseline, and output paths; it supports `SCOOTER_BENCH`.
- **`model.py`** loads UTF-8/UTF-8-BOM JSON, creates `PlannerView`, and exposes ID mappings and simple case helpers.

### Graph and routing

- **`graph.py`** builds a weighted directed graph for the case's selected period. It stores edge IDs, endpoints, distances, and period travel times; `close()` removes edges from routing and invalidates cached matrices.
- `Graph.matrices(policy)` lazily runs Dijkstra from each node and caches node-to-node distance, time, and predecessor information for that closure state. Each matrix row describes one chosen path consistently, so distance/time totals correspond to the same route.
- **`routing.py`** contains generic Dijkstra and A* helpers. Policies are `shortest` (lexicographic `(km, minutes)`), `fastest` (lexicographic `(minutes, km)`), and `composite` (`km + 0.05 * minutes`). The simulator selects a deadline-feasible path from its allowed policies and may fall back to a faster path when necessary.
- A* uses Euclidean distance and the benchmark speed bound where coordinates exist. Coordinate-less reference cases use a zero heuristic. Routing tests check A* against Dijkstra and check heuristic admissibility.

### Imbalance and transport

- **`imbalance.py`** computes `available - target` for each station; positive values are supplies and negative values are demands.
- It greedily pairs the nearest remaining supply/demand using shortest-path distance, optionally applies pair exchanges that reduce transport distance, then splits flows into chunks no larger than van capacity.
- Invariant **I1** is maintained: a station is used only as a supply or only as a demand, never both, and there are no relays. Consequently, every pickup quantity is bounded by the initial surplus and every drop by the initial deficit.

### Construction and optimisation

- **`planner.py`** prepares `Problem` data and tries two feasible initial plans: cheapest insertion and a greedy-like assignment. It keeps the better start.
- **Cheapest insertion** sorts chunks by descending quantity and evaluates feasible van/position pairs, scoring the resulting whole-plan distance and makespan.
- **Greedy assignment** appends each chunk to the van that can complete the delivery earliest, with distance per scooter as a tie-break.
- **Simulated annealing** starts from the best construction plan and tracks the best feasible state found. Its objective is `total_distance + lambda * makespan`; default `lambda` is `0.01`. Feasibility is checked for each proposed route state.
- The annealer caches each van's distance, finish time, and ending load. Candidate routes are compared by their event sequence and referenced chunk definitions; only changed routes are rescored, including routes affected by resource moves. The global objective is aggregated from the cached route metrics.
- **`moves.py`** proposes relocate, swap, reverse/segment, split, merge, and resource-exchange moves. The planner uses `random.Random` seeded from SHA-256 of case ID plus seed salt, not Python's salted `hash()`.
- Nominal difficulty budgets are mapped to fixed iteration counts, which makes the plan reproducible across machine load. Runtime is measured separately. `--fast` scales down iterations; a custom budget scales them proportionally.
- **`decode_stops()`** merges consecutive events at one station into a single stop while preserving drop-then-pickup semantics.

The course-aligned algorithms in the shipped solver are Dijkstra, A*, greedy construction, insertion, and local search/simulated annealing. Min-cost flow appears only in the offline lower-bound experiment; it is not part of the runtime solving path. No MILP or OR-Tools dependency is used.

### Event-driven simulation and re-planning

**`sim.py`** creates one state per van and a global min-heap of next node-arrival times. State includes the current node, load, time, remaining events, current leg/path, in-edge status, executed visits, distance, and unfinished work. The simulator separately tracks stock, picked/delivered chunks, closures, reroute records, and tier counters.

At each processing time it applies all due closures before a new edge entry. If a van is already traversing a closing edge, that edge is completed; only future entries are blocked. A route leg records the exact edges actually driven, including the prefix accumulated before a repair. At a stop, stock and load are updated, with drop-before-pickup behavior represented in the output.

The closure response is layered:

1. **Tier 0 — graph update:** close the event's edges and invalidate route matrices.
2. **Tier 1 — path repair:** retain the next stop and choose a new open path from the van's next node. A reroute record is emitted when a closed edge invalidates the old path.
3. **Tier 2 — residual plan:** on an unreachable stop or a detour exceeding `THETA` (default 20%), rebuild the remaining problem for all unfinished vans. The new starts account for each van's node, ready time, load, and in-transit edge; already picked chunks stay with their van. A feasible current suffix is retained as a warm-start candidate; cheapest insertion is built as an alternative. Seeded simulated annealing starts from the suffix when feasible, and the best construction remains protected. Residual search uses a 0.3–1.0 second nominal budget converted to a deterministic iteration count. Greedy residual assignment is the fallback if neither candidate is feasible. The event heap is rebuilt after the residual plan is installed.
4. **Tier 3 — fallback:** if residual planning cannot produce a plan or repeated attempts fail, discard remaining unserved events and record the fallback. A Tier 3 event is visible as an incomplete result; it is not treated as success.

`advance_to()` supports incremental live playback, and `inject_event()` adds runtime closures. `solution()` serializes executed visits with explicit edge IDs; `reroute_log()` serializes sidecar records. `execution_metrics()` describes actual simulator movement. Once complete, `metrics()` uses the official evaluator result for the emitted stop-only solution and also retains execution metrics for comparison.

The stop-only schema cannot encode deadhead already driven before a Tier 2 repair or idle time before a van receives new work. Therefore, execution and evaluator replay metrics can differ in rare Tier 2 cases. Benchmark tables and reports use official evaluator metrics; the discrepancy is recorded in [`docs/RESULTS.md`](docs/RESULTS.md).

### Reproducible inference and report generation

`experiments/report_results.py` computes paired wins/ties/losses and two-sided exact binomial sign-test p-values for distance and makespan, excluding ties from each test. A complete, non-fast `run_all.py --all` run regenerates `docs/RESULTS.md` from the generated CSVs. Limited or fast development runs skip publishing a canonical report.

### Validation and output

- **`validate.py`** imports the supplied `benchmark.py` by path and wraps its `evaluate()` function. It also provides an independent lightweight checker for schema, station stock totals, pickup/drop quantities, and load/capacity constraints.
- **`export.py`** writes the strict solution JSON, separate reroute JSON, and a Markdown report. The report contains the allocation table, route sheets with traversed edge IDs and per-leg metrics, completeness, unmet targets, makespan, and distance.
- **`cli.py solve`** runs the simulation, calls the official evaluator, writes all three artifacts, prints the evaluation, and returns a failing exit code for incomplete output. `validate` exposes the official checker; `batch` runs case files in worker processes and writes CSV; `demo` injects scripted closures; `live` starts the HTTP UI.

### Live application

`scooter/live/server.py` is a standard-library `ThreadingHTTPServer` around a `LiveController` that owns a case and `Simulation`. The UI is `scooter/live/index.html`, a single-file canvas page that fetches state, draws the graph and vans, and posts user actions.

| Endpoint | Behavior |
|---|---|
| `GET /` | Serve the live canvas application. |
| `GET /case` | Return the case and simulation metadata. |
| `GET /state` | Return time, van positions/loads/stops, stock, closures, and reroutes. |
| `GET /solution` | Return the current solution, reroute log, and metrics. |
| `POST /step` | Advance by `dt` simulated minutes. |
| `POST /play` / `POST /pause` | Start or stop clock-driven playback. |
| `POST /block` | Inject a closure for known edge IDs at current simulation time. |
| `POST /reset` | Rebuild the simulation, optionally for another case. |

Clicking a displayed road sends both directed edge IDs when available. This live UI is distinct from the supplied `additional files/vizualizator.html`, which is a separate browser-side benchmark evaluator and playback tool.

### Experiments

`experiments/common.py` loads the manifest/cases, reconstructs the published stop-only greedy plans into chunks for explicit-path comparison, invokes the solver, and supplies CSV/statistics helpers.

- **`baseline_explicit.py`** materializes paths for the published greedy plans and checks them with the official evaluator.
- **`ablation.py`** compares the published baseline, path policies, transport/insertion construction, SA, and dynamic re-planning.
- **`tradeoff.py`** measures distance/makespan across lambda values.
- **`stress.py`** adds closures to sampled hard cases and records validity and re-planning latency.
- **`optimal_ref.py`** computes offline lower bounds and a higher-budget heuristic reference on a sample; neither is an optimality proof or shipped solving algorithm.
- **`plots.py`** writes dependency-free SVG charts.
- **`report_results.py`** validates the experiment CSVs and generates result tables, sign tests, runtime/distribution summaries, and caveats.
- **`run_all.py`** orchestrates the main batch, baseline, optional full experiments, plots, and (for a complete non-fast `--all` run) the report generator.

Generated CSVs, reports, and plots go under `out/`, which is ignored by Git. The benchmark's original cases, baseline, and reference solutions are read-only inputs. The project does not use saved benchmark solution files as answers for the solver.

## Scale, complexity, and checks

The delivered instances are small enough for pure Python: the largest tier has 64 graph nodes, about 224 directed edges, up to 5 vans, and roughly 60 scooters to move. The relevant costs are:

- All-pairs routing runs Dijkstra once per graph node, approximately `O(N * (E log N))` for a sparse graph, per path policy and closure state.
- Cheapest insertion tests all van and pickup/delivery insertion positions. There are `O(V * L^2)` candidate positions per chunk for route length `L`; each candidate's feasibility check scans the route.
- Annealing uses a fixed, difficulty-derived iteration limit. It compares route signatures and referenced chunk definitions, rescoring only affected routes and aggregating the objective from cached per-route tuples.
- Simulation and official evaluation are linear in the events/stops and traversed edges, apart from heap operations and routing work when a closure causes a repair.

The test suite includes focused tests for decoding, determinism, evaluator differential behavior, export schema, imbalance, move feasibility, no-look-ahead, path policies, residual re-planning, routing, event ordering, and the live HTTP API. The supplied benchmark package has its own evaluator/generator tests. The full command and result tables are documented in [`docs/RESULTS.md`](docs/RESULTS.md).

## Supplied benchmark and visualizer

The delivered corpus contains 1,000 cases: 331 easy, 330 medium, 330 hard, and 9 reference edge cases. The benchmark evaluator checks station stock, van loads/capacity, deadlines, edge connectivity, closure times, and completion. When explicit `edge_ids` are supplied, a closed edge or invalid path is rejected rather than silently repaired.

The supplied visualizer lives at `additional files/vizualizator.html`; its file-import walkthrough is `additional files/VIZUALIZATOR_GUIDE.md`. Load the case, solution, and optional reroute sidecar separately. It replays and validates the uploaded solution in the browser, then shows the complete flag, metrics, route sheets, and playback. It rounds displayed makespan to one decimal place; official JSON output keeps its evaluator precision.

## Verification commands

Run the application tests and the benchmark archive's tests from the repository root:

```powershell
py -3 -m unittest discover -s tests -v
py -3 -m unittest discover -s "additional files\benchmarks_v2\benchmarks_v2" -p "test_*.py" -v
py -3 experiments\run_all.py --all --processes 8
```

The project tests cover routing and heuristic checks, policies, imbalance and chunking, move feasibility, decoding, simulator event order, evaluator differential behavior, no-look-ahead, re-planning cases, export schema, determinism, and the live API.

For module-by-module explanations and presentation questions, see [`docs/EXPLAIN.md`](docs/EXPLAIN.md). For objective and trade-off choices, see [`docs/DECISIONS.md`](docs/DECISIONS.md).
