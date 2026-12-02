# Live Road-Blocking Demo

## Setup

Use the hard case `hard_daytime_s11`: 64 nodes, 5 vans, 2 benchmark closures, deadline 420 min. It is hard enough to show multiple vans but small enough to run interactively.

```powershell
py -3 -m scooter.cli live --case hard_daytime_s11 --port 8000
```

Open `http://127.0.0.1:8000/`.

The UI shows:
- nodes and directed roads from the case coordinates;
- stations with stock/target;
- vans and their loads;
- closed roads in red;
- reroute markers;
- live time, distance, and makespan;
- play/pause, step 1 min, step 5 min, reset, and download.

Clicking a road blocks **both directions**. The server injects the closure at the current simulation time through the same `Simulation.inject_event` path used by the scripted demo.

## 3–4 minute presentation script

1. **Start (20 s).** "This is a 64-node hard case with five vans, 52 stations, and a 420-minute deadline. The plan is complete before any blocking. All paths are explicit edge lists, not evaluator auto-routing."
2. **Play (30 s).** Press Play at speed 10. Point out vans leaving their start nodes and picking up scooters. Show a van carrying several chunks at once, not one scooter at a time.
3. **Block a road (60 s).** Pause or keep playing. Click a road on a van's upcoming route (or the road between the chosen stations). The road turns red and a reroute marker appears. The right panel shows the reroute record and the updated plan.
4. **Explain the tiers (40 s).** "Tier 0 closes the edge and rebuilds matrices. Tier 1 runs A* to the current stop. If the detour is too expensive or the stop is unreachable, Tier 2 rebuilds the residual problem for all unfinished vans, warms seeded simulated annealing from the current suffix, and preserves the best feasible construction. Tier 3 is a greedy fallback if residual planning cannot produce a feasible plan."
5. **Finish and download (30 s).** Let it run to completion. Download the solution and reroute log. Show that the final solution still has explicit `edge_ids` and that reroutes are in a separate file.
6. **Validate (20 s).** Run the validation command below on the downloaded solution, or show the scripted fallback result. "The official evaluator returns complete=true with unmet_target=0."

## Scripted fallback

This is deterministic and does not require a browser:

```powershell
py -3 -m scooter.cli demo "additional files/benchmarks_v2/benchmarks_v2/cases/hard_daytime_s11.json" -o out/demo/hard_daytime_s11.json --block "1:n029_n030,1:n030_n029"
```

Run performed in this repository produced:

- complete: **true**
- distance: **78.56 km**
- makespan: **40.82 min**
- tier counts: **Tier 0 = 2, Tier 1 = 1, Tier 2 = 0, Tier 3 = 0**
- reroute log: one record at 1.64 min for `v0` on `n029_n030`

The `demo` command appends the injected blocks to a copy of the case before official validation, because the original benchmark case is read-only.

Validate an exported solution directly:

```powershell
py -3 -m scooter.cli validate "additional files/benchmarks_v2/benchmarks_v2/cases/hard_daytime_s11.json" out/demo/hard_daytime_s11.json
```

For a runtime-injected block, the case used for validation must include the injected events. The live API test and `demo` command do this automatically.

## Files produced

```text
out/demo/hard_daytime_s11.json
out/demo/hard_daytime_s11.json.reroutes.json
out/demo/hard_daytime_s11.json.report.md
```

The report contains the allocation plan, per-van route sheets, both official metrics, and the reroute count. Load the solution and reroute log into `vizualizator.html` using `VIZUALIZATOR_GUIDE.md`.

## If the browser fails

Use the scripted fallback. It exercises the same simulator and re-planner, produces the same classes of artifacts, and is fully validated by the official evaluator. The live HTTP API is also covered by `tests/test_live_api.py`.
