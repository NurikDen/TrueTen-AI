"""Case loading and the event-free view handed to the planner."""

import json
from pathlib import Path
from typing import Any


PLANNER_FIELDS = (
    "version", "id", "difficulty", "period", "day_type", "deadline_minutes",
    "synthetic", "distance_model", "seed", "nodes", "edges", "stations", "trucks",
)


def load_case(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream)


class PlannerView:
    """A case snapshot that structurally cannot expose closure events."""

    __slots__ = PLANNER_FIELDS

    def __init__(self, case: dict[str, Any]):
        for field in PLANNER_FIELDS:
            if field in case:
                object.__setattr__(self, field, case[field])
        if not hasattr(self, "difficulty"):
            object.__setattr__(self, "difficulty", "unknown")

    def __getitem__(self, key):
        if key not in PLANNER_FIELDS:
            raise KeyError(key)
        return getattr(self, key, None)

    def get(self, key, default=None):
        if key not in PLANNER_FIELDS:
            return default
        return getattr(self, key, default)

    def as_case(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in PLANNER_FIELDS if hasattr(self, field)}

    def __repr__(self):
        return f"PlannerView(id={getattr(self, 'id', None)!r}, nodes={len(getattr(self, 'nodes', []))})"


def planner_view(case: dict[str, Any]) -> PlannerView:
    return PlannerView(case)


def without_events(case: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in case.items() if key != "events"}


def index_by_id(items) -> dict[str, dict]:
    return {item["id"]: item for item in items}


def station_nodes(case_or_view) -> dict[str, str]:
    return {station["id"]: station["node_id"] for station in case_or_view["stations"]}


def truck_starts(case_or_view) -> dict[str, str]:
    return {truck["id"]: truck["start_node_id"] for truck in case_or_view["trucks"]}


def truck_capacity(case_or_view) -> int:
    trucks = case_or_view["trucks"]
    return int(trucks[0]["capacity"]) if trucks else 10


def total_imbalance(case_or_view) -> int:
    return sum(abs(s["available"] - s["target"]) for s in case_or_view["stations"])
