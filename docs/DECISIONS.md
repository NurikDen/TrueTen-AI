# Design Decisions

## Objective

Use a lexicographic objective with a tiny tie-break:

```
feasible & complete >> distance_km >> makespan_minutes
J = distance_km + EPS * makespan_minutes, EPS = 0.01 km/min
```

The CLI exposes `--lambda L` for `J = distance_km + L * makespan_minutes`. Both metrics are reported everywhere; no claim of optimality is made.

Rationale: the brief's primary routing criterion is total distance, while makespan is the second required metric. The small coefficient breaks distance ties toward shorter vans without materially trading distance for time. The trade-off curve is measured in `out/tradeoff.csv`.

## Explicit paths are mandatory

The main table and every shipped solution use explicit `edge_ids` on every stop. The official evaluator's no-`edge_ids` mode is not used as our solving mode. Published greedy solutions are stop-plan-only; `experiments/common.py` reconstructs pickup/delivery chunks FIFO and materializes paths for the comparison baseline.

## No look-ahead

`PlannerView` has `__slots__` containing no `events` field. The planner receives only this view. Closures reach the solver through `Simulation` at their `at_minute`. `tests/test_no_lookahead.py` enforces both properties.

## Determinism versus time budgets

The nominal budgets are easy 0.3 s, medium 1.0 s, hard 3.0 s, and reference 0.05 s. Wall-clock-limited SA is not reproducible: the same case can produce different plans under different CPU load. The shipped defaults map each nominal budget to a fixed iteration count:

| Difficulty | Default iterations |
|---|---:|
| easy | 12,000 |
| medium | 22,000 |
| hard | 20,000 |
| edge | 800 |
| unknown | 8,000 |

`--fast` scales iteration counts by 0.2. A custom `--budget` scales proportionally to the nominal budget. The seed is `sha256(f"{case_id}:{salt}")`; no Python salted `hash()` is used. Runtime remains close to the nominal budgets on the test machine.

## Initial construction

Cheapest insertion is used for the initial plan. Chunks are sorted by descending quantity and inserted into every feasible (van, pickup position, delivery position) slot, minimizing the global objective. A greedy-like assignment is also constructed and the better start is passed to SA as a safeguard, so the result is never worse than the chosen construction start.

## Transport plan and invariant I1

For each station, `delta = available - target`. Supply stations are only pickup sources and demand stations are only drop targets. No station is both source and sink, and no relays are used. This keeps vans independent for stock checks. Each flow is split into chunks of at most the van capacity.

## Path policy

`shortest` compares `(km, minutes)` lexicographically and is the default. `fastest` compares `(minutes, km)` and is used only as a deadline fallback. `composite` is available for experiments. Matrices store the distance and time of the same reconstructed path, so route costs are exact.

A\* uses `h_km = Euclidean distance` and `h_min = Euclidean / 43.75 * 60`; both are admissible because the benchmark's maximum edge speed is 43.75 km/h. Reference cases without coordinates fall back to `h = 0`.

## Dynamic re-planning tiers

- Tier 0: close edges and recompute matrices.
- Tier 1: repair the current leg with A\* while keeping the stop order.
- Tier 2: rebuild the residual problem from each van's next node, ready time, and load; in-transit chunks are bound to their van as delivery-only; unpicked chunks are free; warm-start from the current suffix.
- Tier 3: greedy residual fallback.

`THETA = 0.2`: a detour costing more than 20% of the old leg may trigger a residual re-plan. A Tier 2 re-plan can assign work to a van that has already finished; the heap is rebuilt for every unfinished van after re-planning so those new assignments actually run. This fixed a bug that left four cases incomplete.

Tier 2 compares a valid current suffix with a cheapest-insertion construction, then runs deterministic, bounded SA from the suffix when feasible. It keeps the best feasible construction as a safeguard and uses greedy residual assignment only when neither construction is feasible. Replan seeds are derived from the case seed and stable replan index; the residual iteration budget is bounded independently of wall-clock load.

## Simulation metrics versus official metrics

The emitted solution is always scored by the official evaluator for tables and reports. `Simulation.metrics()` returns that official result once execution has finished. `Simulation.execution_metrics()` additionally exposes the actual simulator clock and driven distance.

These can differ in rare Tier 2 cases for two reasons:

1. A van may drive a prefix before its remaining work is re-planned away; that deadhead cannot be represented in a stop-only solution.
2. A finished van may receive new work at the re-plan minute; the official replay can start the same route earlier because the solution format cannot encode idle time.

In the 1,000-case run, five cases showed such execution/replay differences: four had extra execution distance (at most 1.51 km) and one had a 0.96 min later execution makespan than the official replay. The final solutions are valid and complete; the official metrics are authoritative. This limitation is reported in `docs/RESULTS.md`.

The published baseline contains stop plans without explicit paths. A0e reconstructs those paths using the chosen explicit fastest-path policy; its per-case distance can differ slightly from the published saved greedy result even though tier means round to the same values. Comparisons use the same evaluator and disclose the explicit-path reconstruction.

## Optimality reference

`experiments/optimal_ref.py` uses two offline references on sampled easy cases:

- A min-cost-flow assignment lower bound, plus a Held-Karp two-van routing lower bound, with capacity, precedence, time, and subtour constraints relaxed. This is a valid but weak lower bound.
- A best-known value = minimum of the submitted solver and a 10x-budget SA run. This is a heuristic reference, not an optimum.

The shipped solver does not use min-cost flow or the reference code. The only non-course tool is the offline min-cost-flow lower bound. No MILP/OR-Tools is used.

## Live road blocking

Clicking a road blocks both directions. The live controller injects the closure at the current simulation time through `inject_event`; the simulator applies the same Tier 0–3 logic as benchmark closures. The solution and reroute log remain separate files. Validation of a runtime-blocked solution is done on a copy of the case with the injected events appended, because the original benchmark case is read-only.
