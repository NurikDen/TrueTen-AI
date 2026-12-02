"""Solution, reroute log, route sheet and allocation report serialization."""

import json
from pathlib import Path


def write_json(path, value) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_solution(path, solution) -> None:
    write_json(path, solution)


def write_reroutes(path, log) -> None:
    write_json(path, log)


def allocation_rows(case, solution):
    rows = []
    for route in solution["routes"]:
        for stop in route["stops"]:
            rows.append((route["truck_id"], stop["station_id"], stop.get("pickup", 0),
                         stop.get("drop", 0)))
    return rows


def allocation_markdown(case, solution) -> str:
    lines = ["| Van | Station | Pickup | Drop |", "|---|---|---:|---:|"]
    for van, station, pickup, drop in allocation_rows(case, solution):
        lines.append(f"| {van} | {station} | {pickup} | {drop} |")
    return "\n".join(lines)


def route_sheet_markdown(case, evaluation) -> str:
    stations = {station["id"]: station for station in case["stations"]}
    nodes = {node["id"]: node for node in case["nodes"]}
    lines = []
    for route in evaluation.get("routes", []):
        if not route.get("visits") and not route.get("edge_ids"):
            continue
        lines.append(f"### Van {route['truck_id']}")
        lines.append("")
        lines.append(f"- Total distance: {route['distance_km']:.2f} km")
        lines.append(f"- Finish time: {route['minutes']:.2f} min")
        lines.append(f"- Final load: {route['load']}")
        lines.append("")
        lines.append("| # | Station | Node | Pickup | Drop | Load after | At (min) | Leg km | Leg min | Edges |")
        lines.append("|---:|---|---|---:|---:|---:|---:|---:|---:|---|")
        previous_edge_count = 0
        for index, visit in enumerate(route["visits"], start=1):
            station_id = visit["station_id"]
            node_id = stations[station_id]["node_id"]
            traversed = route.get("traversals", [])[previous_edge_count:visit["edges_traversed"]]
            leg_km = sum(1 for _ in traversed)
            previous_edge_count = visit["edges_traversed"]
            edges = ", ".join(item["edge_id"] for item in traversed)
            start = 0.0 if index == 1 else route["visits"][index - 2]["at_minute"]
            leg_min = visit["at_minute"] - start
            leg_km_value = sum(_edge_km(case, item["edge_id"]) for item in traversed)
            lines.append(
                f"| {index} | {station_id} | {node_id} | {visit['pickup']} | {visit['drop']} | "
                f"{visit['load_after']} | {visit['at_minute']:.2f} | {leg_km_value:.2f} | "
                f"{leg_min:.2f} | {edges} |")
        lines.append("")
    return "\n".join(lines)


def _edge_km(case, edge_id: str) -> float:
    for edge in case["edges"]:
        if edge["id"] == edge_id:
            return float(edge["distance_km"])
    return 0.0


def report_markdown(case, solution, evaluation, reroutes) -> str:
    lines = [
        f"# Route report: {case['id']}",
        "",
        f"- Difficulty: {case.get('difficulty', 'unknown')}",
        f"- Period: {case['period']}",
        f"- Deadline: {case['deadline_minutes']} min",
        f"- Metric 1 (makespan_minutes): {evaluation['makespan_minutes']:.2f}",
        f"- Metric 2 (distance_km): {evaluation['distance_km']:.2f}",
        f"- Complete: {evaluation['complete']}",
        f"- Unmet target: {evaluation['unmet_target']}",
        f"- Reroutes: {len(reroutes.get('reroutes', []))}",
        "",
        "## Allocation plan",
        "",
        allocation_markdown(case, solution),
        "",
        "## Route sheets",
        "",
        route_sheet_markdown(case, evaluation),
    ]
    return "\n".join(lines)


def save_outputs(prefix, case, solution, reroutes, evaluation) -> dict[str, Path]:
    prefix = Path(prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    solution_path = prefix
    reroutes_path = Path(str(prefix) + ".reroutes.json")
    report_path = Path(str(prefix) + ".report.md")
    write_solution(solution_path, solution)
    write_reroutes(reroutes_path, reroutes)
    report_path.write_text(report_markdown(case, solution, evaluation, reroutes), encoding="utf-8")
    return {"solution": solution_path, "reroutes": reroutes_path, "report": report_path}
