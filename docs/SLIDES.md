# Slide Outline

## 1. Title

Scooter Rebalancing: Solver, Simulator, and Real-Time Re-Planner

One-line result: 1,000/1,000 benchmark cases complete with explicit edge paths; mean distance 8.84 / 31.10 / 72.43 km on easy / medium / hard vs 18.39 / 71.80 / 216.46 for the explicit greedy baseline.

## 2. Problem and model

- Shared scooters; 150–200 scooters, 2–5 vans, van capacity 10; vans start empty.
- Weighted directed graph; edge travel times vary by morning/daytime/evening/night.
- Stations have `available` and `target`; all imbalances must be resolved.
- Road closures arrive over time; a van on a closing edge completes it.
- Two metrics: `makespan_minutes` (latest van finish) and `distance_km` (total distance).

Show one case graphic: stations, directed edges, van starts.

## 3. Objective and feasibility

- Feasible and complete first; then minimize distance; then makespan.
- `J = distance_km + 0.01 * makespan_minutes`.
- Explicit `edge_ids` are mandatory on every leg in the main table.
- No look-ahead: the planner never sees `case["events"]`; closures arrive through the simulator.

## 4. Architecture

```
case -> PlannerView -> Graph -> imbalance/chunks
     -> insertion + SA -> Simulation -> solution + reroutes + report
```

- Dijkstra/A* for paths and matrices.
- Transport plan + chunking.
- Cheapest insertion + greedy start.
- Simulated annealing.
- Event-driven simulator with Tier 0–3.
- Standard-library live server and canvas UI.

## 5. Transport plan and chunking

- `delta = available - target`.
- Supplies only pick up; demands only drop; no relays (invariant I1).
- Greedy closest-pair transport plan; split flows into chunks of at most 10.
- Why: separates "what moves" from "which van moves it"; stock checks stay van-independent.

Example: a station with 14 surplus becomes a 10-chunk and a 4-chunk.

## 6. Construction and SA

- Cheapest insertion: for each chunk, try every van and every pickup/delivery position.
- Greedy-like assignment is the fallback start.
- SA moves: relocate, swap, reverse/segment, split, merge, resource.
- Keep best feasible plan; never worse than start.
- Deterministic iteration budgets: easy 12k, medium 22k, hard 20k; `--fast` ×0.2.
- Why fixed iterations: same seed gives the same plan; wall-clock timing does not change results.

## 7. A* and path policies

- `shortest`: `(km, minutes)` lexicographic; default.
- `fastest`: `(minutes, km)`; deadline fallback.
- A* heuristic: straight-line distance, speed bound 43.75 km/h; admissible.
- Reference cases have no coordinates → `h = 0`.
- Closure rebuilds matrices; path repair uses only open edges.

## 8. Dynamic re-planning

- Tier 0: close edges, rebuild matrices.
- Tier 1: A* to the current stop, keep order; log reroute.
- Tier 2: residual problem from next node/ready time/load; in-transit chunks bound; free chunks; warm-started seeded SA with the current suffix, preserving the best feasible construction; greedy fallback.
- Tier 3: greedy fallback.
- Full run reroute counts: easy 19, medium 12, hard 12, edge 3; 0 Tier 3 fallbacks; official evaluator accepted all solutions.
- Stress: 30 hard cases with 3–6 extra closures, 30/30 complete; one Tier 2 at 426.5 ms (single-sample observation).

## 9. Main results

| Tier | n | Complete | Ours km / min | Greedy km / min | Distance W/T/L |
|---|---:|---:|---:|---:|---:|
| easy | 331 | 331 | 8.84 / 15.55 | 18.39 / 24.99 | 331/0/0 |
| medium | 330 | 330 | 31.10 / 41.97 | 71.80 / 61.83 | 330/0/0 |
| hard | 330 | 330 | 72.43 / 77.33 | 216.46 / 112.10 | 330/0/0 |

- 1,000/1,000 complete; 992 distance wins, 8 ties, 0 losses; never worse than the explicit baseline on any case.
- `easy_daytime_s11`: 7.82 km / 11.13 min vs target ≤18.15 km.
- Wall time 151.0 s with 8 processes.

## 10. Ablation

200-case subset, 1,200 runs, 0 errors.

| Method | Easy km | Medium km | Hard km |
|---|---:|---:|---:|
| A0 published greedy | 18.30 | 72.35 | 216.81 |
| A1 explicit shortest | 18.24 | 71.59 | 213.86 |
| A2 + transport/insertion | 10.28 | 31.47 | 72.69 |
| A3 + SA, Tier 1 | 8.76 | 30.78 | 72.69 |
| A4 + Tier 2 | 8.75 | 30.78 | 72.63 |

Headline: the transport plan and multi-chunk insertion produce most of the gain; SA adds easy/medium improvement; dynamic Tier 2 is a safety/repair layer on this closure set.

## 11. Optimality and trade-off

- Lower bound (relaxed assignment + Held-Karp routing), 66 easy cases: mean gap 99.91%, median 90.68%.
- Best-known (min of 10x SA and ours): mean gap 4.24%, median 0.00%, max 36.06%.
- Lower bound is valid but weak; best-known is not proof of optimality.
- Lambda sweep: distance stays near 37.0–37.9 km while mean makespan falls from 48.07 to 30.01 min as lambda rises from 0 to 0.5.

## 12. Live demo

- Start server: `py -3 -m scooter.cli live --case hard_daytime_s11 --port 8000`.
- Click a road; both directions close; reroute marker appears.
- Scripted fallback: 78.56 km / 40.82 min, complete, one reroute.
- Final solution and reroute log download; official evaluator validates.
- Reroute log is a separate file, never inside the solution.

## 13. Limitations and honesty

- Five dynamic cases have execution deadhead/idle time that the stop-only solution cannot encode; official metrics are reported, execution metrics are tracked separately.
- Lower bound is weak; no optimality claim.
- Stress latency has one Tier 2 sample (426.5 ms); it is not a robust p95 estimate.
- Greedy is only a baseline: complete and feasible, no optimality guarantee. Improvement over it does not prove optimality.
- LLM-assisted code/docs were reviewed and tested; benchmark and visualizer were not modified.

## 14. Questions

Backup material:
- `docs/ARCHITECTURE.md` — modules and invariants.
- `docs/EXPLAIN.md` — per-module Q&A.
- `docs/RESULTS.md` — full tables.
- `tests/` — current test suite (see `docs/PROGRESS.md`).
- `out/examples/` — easy, medium, hard outputs.
