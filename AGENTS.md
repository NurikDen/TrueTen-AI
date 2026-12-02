# AGENTS.md — Operating Guide for the LLM Building the Scooter-Rebalancing Prototype

> **Audience:** an LLM coding agent working inside this repository with shell access.
> **Mission:** fully complete the hackathon *product*: a solver + simulator + dynamic re-planner for shared-scooter rebalancing, validated on the 1,000-case benchmark, demonstrated in the visualizer and in a live road-blocking demo, with all documents needed for the presentation.
> **The benchmark (`benchmarks_v2/`) and the visualizer (`vizualizator.html`) already exist. Do not rebuild them.**

Read this file fully before writing code. Follow the phases in order. Do not skip gates.

---

## 0. Ground rules (non-negotiable)

1. **Never modify** anything in `benchmarks_v2/` (cases, manifest, `benchmark.py`, `generate.py`, `reference/`, `results/`) or `vizualizator.html`. Copy if you need a variant.
2. **No look-ahead.** The planner must never read `case["events"]`. Closures reach the algorithm only through the simulator at their `at_minute`. Add a test that enforces this (Phase 6).
3. **No per-case hardcoding.** No lookup of known answers, no reading of `benchmarks_v2/results/solutions/` as an answer source, no case-ID-specific branches. The saved greedy results may be used **only** as a comparison baseline (`results/baseline.csv`).
4. **Honesty in reporting.** Every number in docs comes from a command you actually ran. If a target is missed, say so and give the real number. Never claim optimality; greedy is a baseline, not an optimum.
5. **Course-aligned algorithms.** Core = Dijkstra, A*, greedy construction, local search / simulated annealing (optionally a small genetic algorithm). Non-course tools (min-cost flow, MILP, OR-Tools) may be used **only offline as a reference/cross-check**, never in the shipped solving path. Document this in the README. (Brief: "not considered algorithms … in a very limited way".)
6. **Keep it a prototype, but correct.** Small bugs in docs are tolerable; wrong metrics or invalid solutions are not.
7. **Dependencies:** Python 3.10+ standard library; `numpy` and `matplotlib` allowed (experiments/plots only if numpy is unavailable for the solver). No network access should be needed at run time.
8. **Determinism:** all randomness through `random.Random(seed)`; derive the per-case seed with `hashlib.sha256(case_id.encode()).hexdigest()` (never Python's salted `hash()`).
9. **Work in small commits.** After every logical unit: run tests, commit with a message like `graph: add closure-aware Dijkstra + tests`.
10. **Keep a log.** Maintain `docs/PROGRESS.md` (phase, what was done, commands run, results, open issues). Update it at the end of every phase.
11. **Ask the human only for real decisions** (see §14). Otherwise decide, document the decision in `docs/DECISIONS.md`, and continue.

---

## 1. Problem and requirements (from the brief)

Operator of scooter sharing; working-day periods: **morning, daytime, evening, night**. 150–200 scooters, 2–5 vans, van capacity **10**, vans start **empty**. City = **weighted directed graph** (travel time, varies by period). Roads can be **blocked** by events (accidents/repairs).

Required functionality:

| ID | Requirement | Where it is satisfied |
|----|-------------|-----------------------|
| R1 | Decide which zones each van visits and how many scooters to pick up / drop so that **all imbalances are resolved** | `planner/` |
| R2 | **Total distance of all vans minimised** | `planner/`, `routing` |
| R3 | **Capacity not exceeded** | `planner/` + validator |
| R4 | For each van: **optimal visiting order and path** along the graph considering traffic | `planner/`, `routing` |
| R5 | When a road gets blocked while a van drives, **promptly re-plan** | `sim/`, `replan` |
| R6 | Results per benchmark: **allocation plan**, **route sheet per van** (stops, paths, travel times), **metric 1** = max van time (`makespan_minutes`), **metric 2** = total distance (`distance_km`) | `export/` |
| R7 | **Road blocking in real time** + **simulation demo** + results in presentation | `live/`, `docs/` |

Slide-20 constraints: any stack/LLM allowed; expected to use course algorithms; authors must understand their parts; prototype with working core; no academic misconduct.

---

## 2. Benchmark facts (verified on the delivered archive)

- Archive folder is **`benchmarks_v2/`** (the README text says `benchmarks/`; **check the real path first** with `ls`). Contains: `benchmark.py`, `cases/` (1,000 JSON files), `manifest.json`, `reference/`, `results/` (`baseline.csv`, `example_solution.json`, `solutions/`), `generate.py`, `test_benchmark.py`.
- Tiers: **easy** 331 cases (8 nodes, 2 vans, 1 closure), **medium** 330 (24 nodes, 3 vans, 1 closure), **hard** 330 (64 nodes, 5 vans, 2 closures), plus 9 reference cases (`edge_*`, 5 nodes, 0–1 closure).
- Scooters that must actually move (Σ positive surplus): easy 18–22, medium 41–48, hard 59–66. Stations: ~7 / ~20 / ~52. Edges: ~20 / ~76 / ~224. Deadlines: 180/300/420/540 min.
- Geometry facts: Euclidean distance between node coordinates **≤** `distance_km` of every edge (verified over 105,620 edges); max edge speed = **43.75 km/h**. Hence A* heuristics `h_km = euclid`, `h_min = euclid / 43.75 * 60` are **admissible**. The 9 reference cases have **no coordinates** → A* must fall back to `h = 0`.
- **Baseline (greedy) means** to beat: easy **18.4 km / 25.0 min**, medium **71.8 km / 61.8 min**, hard **216.5 km / 112.1 min** (`results/baseline.csv`, methods `no_op` and `greedy`).
- Sanity target: `easy_daytime_s11` — saved greedy = 18.30 km / 22.96 min; an alternative full solution exists with **18.15 km / 23.46 min**. Our solver must reach **≤ 18.15 km** there.

### Case JSON (key fields)
`id, period, deadline_minutes, nodes[{id,x_km,y_km}], edges[{id,from,to,distance_km,travel_minutes{morning,daytime,evening,night}}] (directed), stations[{id,node_id,available,target}], trucks[{id,start_node_id,capacity,initial_load}], events[{at_minute,edge_ids[]}]`.
Station ≠ node. Use **station ids** in solutions.

### Solution JSON (strict)
```json
{"routes":[{"truck_id":"v0","stops":[
  {"station_id":"s005","pickup":6,"edge_ids":["n007_n006","n006_n005"]},
  {"station_id":"s001","drop":6,"edge_ids":["n005_n004","n004_n001"]}]}]}
```
Only `routes`; per route only `truck_id`, `stops`; per stop only `station_id`, `pickup`, `drop`, `edge_ids`. Each van at most once. At a stop: **drop first, then pickup**. Same-node stop ⇒ `"edge_ids": []`. No depot return required.

### Evaluator semantics (confirm by reading `benchmark.py` — Phase 0)
- Closure event: at `at_minute` the listed edges close permanently; events are applied **before** new edge entries in the same minute; a van already **on** a closing edge completes it.
- With `edge_ids`: evaluator checks connectivity from the current node, edge entry time vs. closures, travel time. Closed edge ⇒ solution **rejected** (no auto-fix). Without `edge_ids`: evaluator routes (fastest path) — **not our mode**.
- Loading/unloading instantaneous. `complete` = all stops done, all stations at target, vans empty.
- `makespan_minutes` = latest van finish; `distance_km` = sum of traversed edge lengths.

### Evaluation conventions (from `uniform_rules_for_everyone.txt`)
- **Main table = full solutions with explicit `edge_ids` on every leg.** A separate, clearly labelled table without `edge_ids` is optional; never mix.
- Check validity and `complete` first; always show **both** `distance_km` and `makespan_minutes`.
- Same evaluator version, same manifest cases, same deadlines for all methods.
- Required wording for README/slides: *"greedy is used as a baseline heuristic. On the published 1,000 scenarios it builds complete feasible solutions within the deadline. It has no guarantee of minimal total distance. Comparison with greedy shows improvement over a baseline; it does not prove optimality."*

---

## 3. Objective (decision already made — record it in `docs/DECISIONS.md`)

Lexicographic with a tiny tie-break:

```
feasible & complete  >>  distance_km  >>  makespan_minutes
J = distance_km + EPS * makespan_minutes,   EPS = 0.01 km/min
```
Also support `--lambda L` to use `J = distance_km + L * makespan_minutes` for a trade-off curve experiment. Report both metrics everywhere.

---

## 4. Target architecture

```
repo/
├─ AGENTS.md                      # this file
├─ README.md                      # written in Phase 9
├─ benchmarks_v2/                 # READ-ONLY
├─ vizualizator.html, VIZUALIZATOR_GUIDE.md   # READ-ONLY
├─ scooter/
│  ├─ __init__.py
│  ├─ model.py        # dataclasses + load_case(); never exposes events to planner
│  ├─ graph.py        # Graph: period weights, closures, APSP matrices
│  ├─ routing.py      # dijkstra(), astar(), path policies
│  ├─ imbalance.py    # supplies/demands, transport plan, chunking
│  ├─ baseline.py     # greedy-like constructive baseline (own implementation)
│  ├─ planner.py      # construct(), local search, SA, plan(state, budget)
│  ├─ moves.py        # SA neighbourhood operators + feasibility
│  ├─ sim.py          # Simulation class (event-driven), edge_ids recorder
│  ├─ replan.py       # tiered re-planning (tier 0–3), reroute log
│  ├─ export.py       # solution/reroute JSON, route sheets, allocation plan
│  ├─ validate.py     # independent solution checker + wrapper over benchmark.py
│  ├─ cli.py          # solve / batch / validate / demo / live
│  └─ live/           # live demo server + single-file HTML UI
├─ tests/             # unittest or pytest
├─ experiments/       # run_all.py, ablation.py, stress.py, tradeoff.py, optimal_ref.py, plots.py
├─ docs/              # PROGRESS.md, DECISIONS.md, ARCHITECTURE.md, RESULTS.md, EXPLAIN.md, DEMO.md, SLIDES.md
└─ out/               # generated solutions/logs/plots (gitignored)
```

Data flow: `case.json → Graph → Planner → Simulation(+Replanner, events revealed over time) → solution.json (+ .reroutes.json) → benchmark.py evaluate / visualizer`.

### Core interfaces (freeze in Phase 1)

```python
# graph.py
class Graph:
    def __init__(self, case: dict): ...            # period weights; all edges open
    def close(self, edge_ids: Iterable[str]) -> None
    def is_open(self, edge_id: str) -> bool
    def out_edges(self, node: str) -> list[Edge]   # open edges only
    def matrices(self, policy: str = "shortest")   # -> (DIST_km[u][v], TIME_min[u][v], NEXT/paths) for current open graph
    def path(self, u: str, v: str, policy: str) -> list[str] | None   # edge_ids, None if unreachable

# routing.py
def dijkstra(graph, src, cost_fn) -> (dist, prev_edge)
def astar(graph, src, dst, cost_fn, h_fn) -> (cost, edge_ids) | None

# imbalance.py
@dataclass Chunk: id:int; src:str; dst:str; q:int      # station ids, 1<=q<=capacity

# planner.py
@dataclass Stop: station_id:str; pickup:int; drop:int
@dataclass VanPlan: truck_id:str; events:list[Event]   # Event=(chunk_id, "P"|"D")
def plan(state: State, budget_s: float, rng) -> Plan

# sim.py
class Simulation:
    def __init__(self, case, planner, hidden_events): ...
    def advance_to(self, t: float) -> None
    def run_to_end(self) -> None
    def inject_event(self, t: float, edge_ids: list[str]) -> None   # live demo
    def state(self) -> dict                                          # for UI
    def solution(self) -> dict;  def reroute_log(self) -> dict
```

---

## 5. Algorithms (specification the code must follow)

### 5.1 Path policies and matrices
Cost tuples compared lexicographically in Dijkstra:
- `shortest`: `(km, minutes)` — default (matches primary criterion).
- `fastest`: `(minutes, km)`.
- `composite`: `km + MU * minutes`, `MU = 0.05` (tunable).
Deadline guard: if a van's plan under `shortest` would exceed the deadline, recompute that leg with `fastest`.

Matrices are **node × node**, computed by running Dijkstra from every node (≤ 64 runs). For each pair store `(km, minutes)` **of the same chosen path**, so route cost is exact. Recompute after every closure.

### 5.2 Imbalance and transport plan
`δ_i = available_i − target_i`; supplies `P = {δ>0}`, demands `Q = {δ<0}`; `Σδ = 0`.
**Invariant I1 (keeps vans independent):** pickups happen only at supply stations (cumulative ≤ δ), drops only at demand stations (cumulative ≤ |δ|); no station is both source and sink; no relays. Then stock checks never depend on other vans' timing.

Transport plan `x_ij`: repeat — choose the pair with minimal `DIST[i][j]` among remaining supplies/demands, move `min(sup, dem)`. Optional exchange hill-climb: for flows `(i→j, i'→j')` swap to `(i→j', i'→j)` if `DIST` sum decreases. Chunking: split each `x_ij` into chunks of size ≤ capacity (`10,10,…,r`).

### 5.3 Route representation and feasibility
A van route = ordered list of events `(chunk, P|D)`. Feasible iff: both events of a chunk are in the **same** route, P before D; `0 ≤ load ≤ cap` after each event; deadline satisfied. Multiple chunks may be on board simultaneously (this is where we beat one-chunk-at-a-time greedy).
Route cost: start node → event nodes via matrices; `km = Σ DIST`, `min = Σ TIME`. Global `J = Σ km + EPS · max(min)`.

### 5.4 Construction
1. **Cheapest insertion:** chunks sorted by `q` desc; for each, try every (van, pickup position, delivery position ≥ pickup) and take minimal ΔJ among feasible.
2. **Greedy-like baseline** (own implementation, reproduces `benchmark.py` description): repeatedly assign the (pickup, delivery) pair to the van that would finish that delivery earliest; ties by distance per scooter.
Start SA from the better of the two (**safeguard: result is never worse than the best start**).

### 5.5 Simulated annealing (`moves.py`, `planner.py`)
Moves (choose uniformly, check feasibility, reject infeasible):
`relocate(chunk→other van/positions)`, `swap(chunks between vans)`, `or-opt/segment reverse within a route (precedence-checked)`, `split(chunk→two chunks)`, `merge(two chunks with same src,dst in same van)`, `resource(swap suppliers of two chunks with different dst)`.
Schedule: `T0` calibrated so ≈60% of worsening moves are accepted over a 200-move probe; geometric cooling `alpha = 0.995`; iteration count bounded by a **time budget** (defaults: easy 0.3 s, medium 1 s, hard 3 s) and 5 restarts (seeded); keep best-so-far. Re-evaluate only changed routes (cache per-route cost). Hill-climbing (`alpha=0`) available for ablation.
Optional (only if everything else is done): a small GA (order crossover on event sequences) as an alternative optimiser.

### 5.6 Decoder
Merge consecutive events at the same station into one stop (`drop` first, then `pickup`). Quantities = chunk sizes. Output stops with `pickup`/`drop` ints.

### 5.7 Dynamic re-planning (`sim.py`, `replan.py`)
Simulation loop (event-driven, one global clock):
1. Next time `t = min(next closure, next van node-arrival)`.
2. At time `t` apply **all closures with `at_minute ≤ t` first**, then process van entries at `t` (matches evaluator order; use `1e-9` tolerance).
3. A van that is on an edge continues to its head node; entering the next edge requires it to be open at entry time.
4. At every stop execute `drop` then `pickup`, update stock/load.
5. Record `edge_ids` actually driven since the previous stop (including edges driven before a re-route).

On each closure event:
- **Tier 0:** `graph.close(...)`, recompute matrices; mark vans whose **not-yet-entered** remaining path contains a closed edge (or whose next stop became unreachable).
- **Tier 1 – path repair:** from the van's next node (current node, or head of the edge it is traversing) run **A\*** to the current target stop on the updated graph; keep stop order. Log a reroute record.
- **Tier 2 – plan repair** when: a stop is unreachable, the deadline is at risk, or detour cost > `THETA` (20% of the leg's cost): build the **residual problem** — each van at its next-node with ready time and load; in-transit chunks (picked, not delivered) bound to their van as delivery-only; unpicked chunks free (optionally recompute the transport plan for unpicked quantities); warm-start SA from the current suffix with a 0.3–1 s budget. Freeze executed prefixes.
- **Tier 3 – fallback:** greedy residual assignment; log a warning.
Reroute log record: `{"at_minute","truck_id","node_id","station_id","closed_edge_ids","old_edge_ids","new_edge_ids"}` written to `<solution>.reroutes.json` as `{"reroutes":[...]}` (**separate file**; never inside the solution).

---

## 6. Phase plan with gates

Each phase ends with a **gate**. Do not start the next phase until the gate passes. Record gate results in `docs/PROGRESS.md`.

### Phase 0 — Recon (no code yet)
Tasks:
1. `ls` repo; locate benchmark dir; run `python3 -V`.
2. Read `benchmarks_v2/benchmark.py` completely: find the evaluation entry points (function names), the closure/time semantics, how stock is checked across vans, tolerance of floating-point, the greedy `solve`. **Write down any divergence from §2** in `docs/DECISIONS.md` and follow the real code.
3. Run: `python3 benchmarks_v2/benchmark.py evaluate benchmarks_v2/cases/edge_closure_detour.json benchmarks_v2/results/example_solution.json` and the unit tests `python3 -m unittest discover -s benchmarks_v2 -p 'test_*.py' -v`.
4. Skim `vizualizator.html` only for the I/O it needs (solution JSON, reroute log) — see `VIZUALIZATOR_GUIDE.md`.
5. Create the skeleton (`scooter/`, `tests/`, `experiments/`, `docs/`, `.gitignore` with `out/`), `docs/PROGRESS.md`, `docs/DECISIONS.md` (include the objective from §3).

**Gate 0:** evaluator and its tests run; skeleton committed; semantics notes written.

### Phase 1 — Graph, routing, validator
Tasks:
1. `model.py`: loader; a `PlannerView` that excludes `events` by construction.
2. `graph.py` + `routing.py` per §5.1 (Dijkstra, A*, three policies, closure-aware, APSP matrices, path reconstruction as `edge_ids`).
3. `validate.py`: import `benchmark.py` as a module and wrap its evaluator (`validate(case, solution) -> dict`); add an independent lightweight checker for capacity/precedence/stock for fast SA-side assertions.
4. Tests: Dijkstra == A* costs on random pairs of 50 cases; **A\* heuristic admissibility** over all cases with coordinates (`h ≤ true cost`); closure removes edges; unreachable returns `None`; reference cases without coordinates work with `h=0`.

**Gate 1:** all tests green; admissibility test passes on all cases.

### Phase 2 — Vertical slice (simple but complete)
Tasks:
1. `imbalance.py` (supplies/demands, transport plan, chunking).
2. `baseline.py` (greedy-like). `planner.construct()` (cheapest insertion).
3. `sim.py` **static version**: executes plans, records `edge_ids` (events handled in Phase 6 — here use closure-free paths but still emit explicit `edge_ids`).
4. `export.py` (solution JSON) + `cli.py solve case.json -o sol.json`.
5. `experiments/run_all.py`: runs all 1,000 cases (multiprocessing), validates each with the official evaluator, writes `out/results_<tag>.csv` with columns `case_id,difficulty,period,method,complete,unmet_target,distance_km,makespan_minutes,runtime_ms,reroute_count,error`.
6. **Because closures exist in every non-reference case, a static plan may enter closed roads and be rejected.** For this phase the simulation must already apply closures at their `at_minute` (revealed to the simulator, **not** the planner) and use **Tier 1 path repair** (A*) so emitted paths are valid. Tier 2/3 come later.

**Gate 2:** 1,000/1,000 results `complete=true` via the **official** evaluator with explicit `edge_ids`; simulator metrics equal evaluator metrics (|Δ| ≤ 0.01) on all cases (differential test `tests/test_differential.py`); visualizer loads one easy, one medium, one hard output and shows the same numbers as the evaluator.

### Phase 3 — Optimisation
Tasks:
1. `moves.py` + SA in `planner.py` per §5.5; calibrate `T0`; implement time budgets; seeds from sha256.
2. Decoder per §5.6; incremental route-cost caching.
3. Property tests: for 200 random cases and random move sequences, every accepted state stays feasible (precedence, load, I1); decoded stops pass the independent checker.
4. Tune on a **development subset** (e.g. every 5th case by sorted ID); report on **all** cases at the end.

**Gate 3:** mean `distance_km` lower than baseline mean in **each** tier (easy < 18.4, medium < 71.8, hard < 216.5 as baseline); per-case never worse than own greedy-like start; `easy_daytime_s11 ≤ 18.15 km`; still 1,000/1,000 complete; runtime within budgets.

### Phase 4 — Path-policy and component ablation (E2)
Implement ablation flags and run: **A0** official greedy (from `baseline.csv`); **A1** own greedy plan + `shortest` paths; **A2** + transport plan; **A3** + SA; (A4 added in Phase 6). Purpose: separate the gain from path policy from the gain from planning. Save `out/ablation.csv` and a bar chart.

**Gate 4:** ablation table produced and committed to `docs/RESULTS.md` (real numbers).

### Phase 5 — Optimality reference (E4, offline only)
`experiments/optimal_ref.py`: on easy cases (≤7 stations, ≤22 movable scooters) compute a reference optimum or best-known value by exhaustive search with pruning (preferred) or a MILP used strictly offline. Report mean gap of our solver to the reference on ≥ 50 easy cases. If infeasible in the time available, report a lower bound instead (e.g. min-cost transport distance without van-start legs) and label it as a bound.

**Gate 5:** gap table in `docs/RESULTS.md`, with the method named and limited to offline use.

### Phase 6 — Dynamic re-planning (full)
Tasks:
1. Implement Tiers 0–3 per §5.7; reroute log; `Simulation.inject_event`, `advance_to`, `state`.
2. Residual-problem builder (van next node/ready time/load, bound in-transit chunks, free chunks); warm-started SA; re-plan latency measurement (`replan_ms`).
3. **No-look-ahead test:** run the planner with a case whose `events` were deleted; results must equal the normal run's *initial plan* (deterministic seed). Also assert in code that `PlannerView` has no `events`.
4. Edge-case tests (each a small hand-built case): closure at minute 0; two simultaneous closures; closure of the edge a van is traversing; closure of a cut edge forcing Tier 2; closure after a van finished; two closures hitting different vans; closure making a delivery detour exceed `THETA`.
5. Stress (E5, `experiments/stress.py`): regenerate cases with `generate.py --seeds ...` plus programmatically added extra closures (3–6 per hard case) — validate with the official evaluator; report failure rate and `replan_ms` p50/p95/max.
6. Ablation **A4**: dynamic re-planning (Tier 1+2) vs. path repair only (Tier 1).

**Gate 6:** no run enters a closed edge (evaluator never reports `invalid or closed edge`); 1,000/1,000 complete; edge-case tests green; hard-tier re-plan latency p95 < 1 s; no-look-ahead test green; reroute logs load in the visualizer and show ⟳ markers.

### Phase 7 — Live road-blocking demo (R7)
Build `scooter/live/` using only the standard library:
- `server.py` (`http.server`/`socketserver`, JSON): `GET /case`, `GET /state` (time, van positions with edge progress, loads, planned stops, closed edges, reroute log), `POST /step {dt}`, `POST /play {speed}`, `POST /block {edge_ids}` (maps to `Simulation.inject_event(now, edge_ids)`; block both directions of the clicked road), `POST /reset {case_id}`, `GET /solution` (current solution so far).
- `index.html` (single file, inline JS/CSS, canvas): draws nodes/edges from coordinates (auto-layout fallback for the 9 coordinate-less cases), stations with stock/target, vans moving along edges, **click a road to block it**, closed roads in red, reroute markers, live metrics panel (time, distance), button to download the final solution + reroute log (for the visualizer).
- `cli.py live --case <id> --port 8000`.
- Scripted variant: `cli.py demo --case <id> --block "<minute>:<edge_id>,..."` that injects closures and writes solution + reroute log.
- Verify by test: run the server in a thread, POST `/block`, assert a reroute record appears and the final solution validates through the official evaluator.
- Write `docs/DEMO.md`: exact commands, which case to use (a hard case with 5 vans), what to click, what to say (3–4 min script).

**Gate 7:** live demo works end-to-end on a hard case; blocked-at-runtime solution validates with the official evaluator (when injected events are added to a *copy* of the case for validation); screenshots (if a headless browser is available, e.g. Playwright; otherwise state that UI was not visually verified).

### Phase 8 — Full evaluation (E0, E1, E3, E6)
- **E0** correctness: final run on all 1,000 cases (+9 reference cases), official evaluator, explicit `edge_ids`.
- **E1** main comparison per tier: mean, median, p10/p90 of `distance_km` and `makespan_minutes`; counts of wins/ties/losses vs. greedy; paired Wilcoxon signed-rank (`scipy` optional; otherwise implement a sign test); runtime stats. Box plots.
- **E3** parameter study: SA budget, `alpha`, `THETA`, `MU`, `EPS/LAMBDA` → trade-off curve (distance vs. makespan).
- **E6** unit-test suite green (`python3 -m unittest discover -s tests -v`).
- Generate `docs/RESULTS.md` with tables **by tier**, both metrics, ablation, optimality gap, stress results, limitations. Main table uses explicit `edge_ids`; optional stop-plan-only table is separate and labelled.

**Gate 8:** all tables reproducible from one command (`make results` or `python3 experiments/run_all.py --all`); numbers in `docs/RESULTS.md` match the CSVs.

### Phase 9 — Documentation and presentation material
Produce:
- `README.md`: install + 3-command quickstart, solution format, how to run solver/batch/live demo/visualizer, reproduction of every table, algorithm list with the course/non-course statement, AI-assistance disclosure (which parts were LLM-generated and reviewed), the required greedy wording (§2), limitations.
- `docs/ARCHITECTURE.md`: modules, data flow, invariants (I1, no look-ahead, frozen prefixes), complexity notes.
- `docs/EXPLAIN.md`: for **each module**, a short "how it works / why this algorithm / likely questions and answers" so each team member can explain it (slide 20 requires understanding).
- `docs/SLIDES.md`: slide-by-slide outline with the real results (problem & model; architecture; transport plan + SA; A* and path policies; dynamic re-planning tiers; results tables with both metrics; ablation; live demo; limitations).
- Example outputs for the presentation: `out/examples/` with one easy/medium/hard case: case id, solution JSON, reroute log, route sheet, allocation plan.

**Gate 9:** a new reader can run the quickstart; every claim in the README is backed by a file in `docs/` or `out/`.

---

## 7. Outputs required per solved case (R6)

`cli.py solve <case> -o out/sol.json` must write:
1. `sol.json` — official solution format (with explicit `edge_ids`).
2. `sol.json.reroutes.json` — reroute log.
3. `sol.json.report.md` — **allocation plan** (van → stations with pickup/drop quantities), **route sheet per van** (stop sequence, edge ids, per-leg km/min, cumulative time, load after each stop), **metric 1** (`makespan_minutes`) and **metric 2** (`distance_km`) taken from the official evaluator output.
Then automatically run the evaluator and print its JSON; exit code ≠ 0 if invalid or incomplete.

---

## 8. Testing checklist (all must exist)

| Test | Purpose |
|------|---------|
| `test_routing.py` | Dijkstra vs A*; admissibility; closures; unreachable |
| `test_policies.py` | `shortest` ≤ km of `fastest`; `fastest` ≤ minutes of `shortest` |
| `test_imbalance.py` | Σδ=0, chunk sizes ≤ cap, I1 holds |
| `test_moves.py` | Move feasibility invariants (property-based with seeds) |
| `test_decoder.py` | Merged stops: drop-then-pickup, ints, load ≤ cap |
| `test_sim_semantics.py` | Event-before-entry order; van on closing edge completes it; same-minute events |
| `test_differential.py` | Simulator metrics == official evaluator on ≥ 200 sampled cases (all 1,000 in the full run) |
| `test_no_lookahead.py` | Planner independent of `events` |
| `test_replan_edgecases.py` | The 7 edge cases of Phase 6 |
| `test_export.py` | Strict schema: only allowed keys; station ids; reroute log separate |
| `test_live_api.py` | `/block` → reroute record → valid final solution |

Commands (put them in a `Makefile`): `make test`, `make solve CASE=...`, `make batch`, `make results`, `make live CASE=...`.

---

## 9. Performance and engineering notes

- Pure Python is sufficient: ≤ 64 nodes, ≤ ~60 events per plan. Precompute matrices once per closure state; per-route cost caching in SA; avoid deep copies in the inner loop (use index-based representations).
- Batch of 1,000 cases: use `multiprocessing.Pool(os.cpu_count())`; default budgets (easy 0.3 s, medium 1 s, hard 3 s) ⇒ roughly 15–25 min single-core. Provide `--fast` (budgets ×0.2) for CI/dev.
- Floating point: compare times with tolerance `1e-9`; round only when printing (2 decimals).
- Log reasons for Tier 2/3 triggers; keep logs in `out/logs/`.

---

## 10. Common pitfalls (check against the guide's error table)

| Symptom | Cause | Fix |
|---|---|---|
| `Unknown station: n005` | node id used instead of station id | use `station_id` |
| `invalid or closed edge` | `edge_ids` contains edge closed at entry time, or not starting at the van's current node | record actually driven edges; re-route at closure; emit paths from the simulator, not from the pre-plan |
| `path does not reach …` | missing tail of path after re-route | store full leg (prefix + new path) |
| `insufficient stock or load` | drop before pickup order wrong / merged stops mis-ordered | decoder: drop first |
| `capacity exceeded` | decoder merged events increasing load | verify with the checker after decoding |
| `deadline exceeded` | `shortest` path too slow | deadline guard falls back to `fastest` |
| `complete:false` with 0 km | nothing moved | never accept; no-op is not an improvement |
| extra keys rejected | reroute log inside solution | keep it in a separate file |

---

## 11. Definition of Done (all boxes must be ticked with evidence)

- [ ] 1,000/1,000 benchmark cases (+9 reference) **valid and `complete`** with explicit `edge_ids`, official evaluator.
- [ ] Mean `distance_km` below greedy in **every** tier; per-case never worse than own greedy-like start; `easy_daytime_s11 ≤ 18.15 km`.
- [ ] Both metrics reported everywhere; main table separated from any stop-plan-only table.
- [ ] Differential test: simulator = evaluator on all cases.
- [ ] Dynamic re-planning with no look-ahead; edge-case tests; hard-tier re-plan p95 < 1 s; reroute logs visualised.
- [ ] Live road-blocking demo works; scripted fallback exists; `docs/DEMO.md` written.
- [ ] Ablation (A0–A4), optimality-gap reference, stress test, trade-off curve done with real numbers.
- [ ] README, ARCHITECTURE, EXPLAIN, RESULTS, SLIDES, DEMO, PROGRESS, DECISIONS written.
- [ ] AI-assistance disclosure included; non-course algorithms confined to offline reference and documented.
- [ ] `git status` clean; final tag `v1.0`.

---

## 12. Final report format (print when finished)

```
STATUS: DONE | PARTIAL
Gates passed: 0..9 (list)
Main results (official evaluator, explicit edge_ids):
 tier | n | complete | mean km (ours / greedy) | mean min (ours / greedy) | wins/ties/losses
 ...
Optimality gap (easy, n=..): mean x.x% (method: ...)
Dynamic: closures handled N; Tier1 N1, Tier2 N2, Tier3 N3; replan p95 = .. ms
Known limitations: ...
How to reproduce: <commands>
Files produced: <list>
```
Do not report DONE if any Definition-of-Done box lacks evidence.

---

## 13. Priority order if time runs short

1. Gate 2 (valid, complete, explicit paths, differential test) — **must have**.
2. Gate 3 (beats greedy) and Gate 6 (dynamic re-planning, no closed-edge entry).
3. Phase 7 live demo (required by brief: "blocking of roads in real-time", "simulation demonstrated").
4. Phase 8 tables and Phase 9 documents.
5. Phases 4–5 depth (ablation detail, optimality gap) — never skip entirely; reduce sample sizes instead.
6. Optional: GA alternative, extra plots.

## 14. When to ask the human

Ask (once, concisely, with a proposed default) only if: the real `benchmark.py` semantics contradict this guide in a way that changes the objective; the evaluator rejects the required output format; an acceptance target is unreachable after honest effort and a trade-off decision is needed; or an action would modify read-only files. Otherwise decide, log in `docs/DECISIONS.md`, continue.
