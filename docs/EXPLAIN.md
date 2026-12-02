# Module Explanations and Presentation Q&A

## `model.py` — loading and no-look-ahead

**How it works.** `load_case` reads a JSON case. `PlannerView` copies only static fields (`nodes`, `edges`, `stations`, `trucks`, period, deadline, etc.) into a slotted object. `events` is not in `PLANNER_FIELDS` and is not a slot.

**Why.** It makes look-ahead structurally difficult, not just a coding convention.

**Likely questions.**
- *Can the planner see closures?* No. Closures are injected into the simulator at their `at_minute`.
- *What if someone passes the raw case?* `solve_plan` receives the view from `Simulation`; the no-look-ahead test deletes `events` and checks the initial plan is identical.
- *What about case difficulty?* It is copied for budget selection only; it does not reveal closure timing.

## `graph.py` — weighted directed graph

**How it works.** Edges have distance and four period travel times. `Graph` stores open edges, supports `close`, and computes all-pairs matrices by running Dijkstra from every node. The matrix stores the distance and minutes of the same reconstructed path.

**Why.** Routes need exact path costs under the active traffic period and current closures. Recomputing all pairs after a closure is cheap at 64 nodes.

**Likely questions.**
- *Why not Floyd–Warshall?* Dijkstra from every node is straightforward and preserves paths; the graph is sparse.
- *What happens after closing an edge?* Matrices are invalidated and rebuilt with closed edges omitted.
- *Are edges directed?* Yes; reverse directions must be checked separately.

## `routing.py` — Dijkstra and A*

**How it works.** Dijkstra compares tuples `(km, minutes)` for `shortest` or `(minutes, km)` for `fastest`; the composite policy uses a scalar. A* uses the Euclidean heuristic divided by the maximum benchmark speed (43.75 km/h), with zero heuristic for coordinate-less reference cases.

**Why.** Dijkstra gives exact shortest paths; A* speeds up repeated point-to-point repair. The heuristic is admissible, so A* returns the same optimal cost.

**Likely questions.**
- *Is the heuristic always admissible?* Yes, because straight-line distance is at most every edge's road distance and the speed bound is the maximum in the benchmark. `test_routing.py` checks edge-wise admissibility over all cases.
- *Why two policies?* Distance is primary; fastest is a deadline fallback.
- *Does A* handle closures?* It uses only open edges at call time.

## `imbalance.py` — what must move

**How it works.** For each station, `delta = available - target`. Positive stations supply scooters; negative stations demand them. The transport plan repeatedly matches the closest supply/demand pair, moves the smaller quantity, and splits flows into chunks of at most the van capacity.

**Why.** A transport plan decouples "what moves" from "which van moves it", making route construction easier. Invariant I1 keeps stock checks independent between vans.

**Likely questions.**
- *Why not let a station be both source and sink?* That creates relays and cross-van timing dependencies. I1 avoids them.
- *What if total supply does not equal total demand?* The benchmark is balanced; the code asserts `sum(delta) == 0`.
- *Why chunks?* A flow larger than 10 must be split because a van can carry at most 10.

## `planner.py` — construction and simulated annealing

**How it works.** Cheapest insertion starts with empty routes and inserts each chunk's pickup/delivery at the best feasible positions, minimizing the global objective. A greedy-like assignment builds an alternative start; the better start goes to SA. SA applies relocate, swap, reverse/segment, split, merge, and resource moves, keeps the best feasible plan, and uses a deterministic iteration budget.

**Why.** Cheapest insertion gives a strong feasible start; SA explores assignments that greedy one-chunk-at-a-time construction misses, especially carrying multiple chunks simultaneously.

**Likely questions.**
- *Is the final plan guaranteed no worse than the start?* Yes; the best-so-far is retained and checked in `test_determinism.py`.
- *Why fixed iterations instead of wall-clock?* Reproducibility. The nominal budgets map to a fixed iteration table; runtime is measured separately.
- *What makes a move feasible?* Precedence, load bounds, capacity, deadline, and I1. Infeasible moves are rejected.
- *What does EPS do?* It breaks distance ties toward lower makespan without changing the primary distance objective materially.

## `moves.py` — neighbourhood

**How it works.** The move generators mutate route event sequences and evaluate changed routes. They return `None` or an infeasible candidate if precedence/load/deadline fails.

**Why.** A diverse neighbourhood lets SA escape greedy local minima. Relocate and swap change van assignment; segment moves change order; split/merge/resource moves change chunking and suppliers.

**Likely questions.**
- *Are moves guaranteed to preserve both pickup and delivery?* A delivery must follow its pickup; the evaluator rejects otherwise.
- *How are route costs cached?* The planner evaluates affected routes and keeps per-route metrics; only changed routes are recomputed.
- *Can a move violate capacity?* It is checked after every event and rejected.

## `sim.py` — event-driven simulator

**How it works.** The simulator keeps a heap of van arrival events. At each minute it applies all closures with `at_minute <= minute + 1e-9` first, then processes the van. It records every traversed edge and every visit. If a path contains a closed edge, Tier 1 repairs it with A*. Unreachable targets or expensive detours can trigger Tier 2 residual re-planning.

**Why.** The evaluator applies closures in time order and lets vans already on an edge finish it; the simulator mirrors those semantics. Recording actual paths ensures explicit `edge_ids` are valid.

**Likely questions.**
- *What if a closure appears while a van is on the edge?* It completes the edge; only the next entry must be open.
- *What happens at the same minute as a closure?* Closures are applied before entry, matching the evaluator.
- *What is the Tier 2 residual problem?* Each van starts at its next node with its ready time and load; in-transit chunks are delivery-only; unpicked chunks are free.
- *Why is the heap rebuilt after Tier 2?* New work may be assigned to an idle van. Rebuilding schedules every unfinished van, which fixed four incomplete cases.
- *Why can execution metrics differ from official metrics?* A Tier 2 re-plan can discard a driven prefix or assign new work to a previously idle van. The stop-only solution cannot encode deadhead or waiting. Tables use the official metrics; `execution_metrics()` exposes the actual clock/path.

## `replan.py` — residual construction

**How it works.** Builds a `Problem` with residual starts, pre-picked chunks, and current route suffixes. It compares a feasible suffix with a cheapest-insertion plan, anneals from the suffix when feasible, and preserves the best construction as a safeguard. Greedy residual assignment is the fallback if no feasible start can be built.

**Why.** Reusing the same construction and validation code keeps dynamic plans consistent with the main solver.

**Likely questions.**
- *Are already executed stops frozen?* Yes; only the suffix is rebuilt.
- *How does Tier 2 improve the suffix?* A deterministic seed drives a bounded SA search; only changed routes are rescored.
- *What if residual construction fails?* Greedy residual assignment is attempted; if that also fails, Tier 3 drops unserved stops and the run is reported incomplete rather than silently invalid.
- *What does THETA mean?* A detour more than 20% longer than the old leg may justify a full residual re-plan.

## `validate.py` — official and independent checks

**How it works.** Loads `benchmark.py` as a module and calls its `evaluate`. The independent checker validates schema, stock, load, capacity, and final targets without the evaluator.

**Why.** Official evaluation is the source of truth for tables; the independent check gives fast SA-side assertions and catches schema errors.

**Likely questions.**
- *Is the official evaluator modified?* No; it is imported read-only.
- *What does the checker not verify?* It does not verify road connectivity or closures; the official evaluator and simulator do.

## `export.py` — deliverables

**How it works.** Writes the strict solution, a separate reroute log, a Markdown allocation plan, route sheets, and official metrics.

**Why.** The brief requires an allocation plan, per-van route sheet, and both metrics; the evaluator rejects extra keys, so reroutes must be separate.

**Likely questions.**
- *Where are reroutes?* In `<solution>.reroutes.json`, never in the solution.
- *Which metrics are printed?* Official `makespan_minutes` and `distance_km`.
- *Does the report use station IDs?* Yes; node IDs appear only in route-sheet path details.

## `live/` — road-blocking demo

**How it works.** The server holds one `Simulation`; `/step` and `/play` advance it, `/block` injects closures at the current time, `/state` returns van positions, loads, planned stops, closed edges, reroutes, and metrics. The browser draws the graph and supports clicking a road.

**Why.** It demonstrates the dynamic requirement interactively without external dependencies.

**Likely questions.**
- *Does blocking both directions work?* The UI sends both edge IDs; the controller filters unknown IDs and injects the rest.
- *Can the final solution be validated?* Yes; `/solution` returns it, and the demo appends injected events to a copy of the case for official validation.
- *What happens if a road is blocked after a van finishes?* It is too late to affect that van; the closure still appears in the log/state.

## `experiments/` — evidence

**How it works.** Scripts run the solver or baseline over cases, validate with the official evaluator, aggregate CSVs, generate paired exact sign tests and `docs/RESULTS.md`, and draw SVG plots.

**Why.** Every claim in the report comes from a command that was actually run.

**Likely questions.**
- *Is A0 the same as the published greedy?* A0 uses the saved stop plan; A0e materializes explicit fastest paths. Their tier means round to the same values, though a small number of individual distances differ.
- *What is the optimality gap?* It is a gap to a weak lower bound and a heuristic best-known, not an optimality proof.
- *Are all tables reproducible?* Yes, from `py -3 experiments/run_all.py --all --processes 8`; this full non-fast run regenerates the source CSVs and report.
