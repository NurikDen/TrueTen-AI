"""Supply/demand balancing, transport plan and chunking."""

import math
from dataclasses import dataclass

from .graph import Graph
from .model import station_nodes, truck_capacity


@dataclass(frozen=True, slots=True)
class Chunk:
    id: int
    src: str
    dst: str
    q: int


def balances(case) -> dict[str, int]:
    return {station["id"]: int(station["available"]) - int(station["target"])
            for station in case["stations"]}


def supply_demand(case):
    balance = balances(case)
    supply = {sid: q for sid, q in balance.items() if q > 0}
    demand = {sid: -q for sid, q in balance.items() if q < 0}
    return supply, demand


def transport_plan(case, graph: Graph, exchange: bool = True) -> dict[str, dict[str, int]]:
    supply, demand = supply_demand(case)
    nodes = station_nodes(case)
    matrices = graph.matrices("shortest")
    remaining_supply = dict(supply)
    remaining_demand = dict(demand)
    flows: dict[str, dict[str, int]] = {src: {} for src in supply}

    def distance(src: str, dst: str) -> float:
        return matrices.km(nodes[src], nodes[dst])

    while True:
        srcs = [sid for sid, q in remaining_supply.items() if q > 0]
        dsts = [sid for sid, q in remaining_demand.items() if q > 0]
        if not srcs or not dsts:
            break
        best = None
        for src in sorted(srcs):
            for dst in sorted(dsts):
                d = distance(src, dst)
                if not math.isfinite(d):
                    continue
                candidate = (d, src, dst)
                if best is None or candidate < best:
                    best = candidate
        if best is None:
            raise ValueError("transport plan failed: no reachable supply/demand pair")
        _, src, dst = best
        q = min(remaining_supply[src], remaining_demand[dst])
        flows[src][dst] = flows[src].get(dst, 0) + q
        remaining_supply[src] -= q
        remaining_demand[dst] -= q

    if exchange:
        _improve_exchange(flows, nodes, distance, max_passes=100)
    return flows


def _improve_exchange(flows, nodes, distance, max_passes: int) -> None:
    for _ in range(max_passes):
        improved = False
        sources = sorted(flows)
        for a in range(len(sources)):
            src_a = sources[a]
            for b in range(a + 1, len(sources)):
                src_b = sources[b]
                dests_a = sorted(flows[src_a])
                dests_b = sorted(flows[src_b])
                for dst_a in dests_a:
                    for dst_b in dests_b:
                        if dst_a == dst_b:
                            continue
                        if dst_a not in flows[src_a] or dst_b not in flows[src_b]:
                            continue
                        q = min(flows[src_a][dst_a], flows[src_b][dst_b])
                        if q <= 0:
                            continue
                        old = distance(src_a, dst_a) + distance(src_b, dst_b)
                        new = distance(src_a, dst_b) + distance(src_b, dst_a)
                        if new < old - 1e-12:
                            _transfer(flows[src_a], dst_a, flows[src_b], dst_b, q)
                            flows[src_a][dst_b] = flows[src_a].get(dst_b, 0) + q
                            flows[src_b][dst_a] = flows[src_b].get(dst_a, 0) + q
                            improved = True
        if not improved:
            break


def _transfer(row_a, dst_a, row_b, dst_b, q: int) -> None:
    row_a[dst_a] -= q
    row_b[dst_b] -= q
    if row_a[dst_a] == 0:
        del row_a[dst_a]
    if row_b[dst_b] == 0:
        del row_b[dst_b]


def chunk_flows(case, flows: dict[str, dict[str, int]]) -> list[Chunk]:
    capacity = truck_capacity(case)
    chunks: list[Chunk] = []
    next_id = 0
    for src in sorted(flows):
        for dst in sorted(flows[src]):
            quantity = flows[src][dst]
            while quantity > 0:
                q = min(quantity, capacity)
                chunks.append(Chunk(next_id, src, dst, q))
                next_id += 1
                quantity -= q
    return chunks


def chunks_for_case(case, graph: Graph, exchange: bool = True) -> list[Chunk]:
    return chunk_flows(case, transport_plan(case, graph, exchange))


def verify_chunks(case, chunks: list[Chunk]) -> None:
    supply, demand = supply_demand(case)
    used_supply: dict[str, int] = {}
    used_demand: dict[str, int] = {}
    capacity = truck_capacity(case)
    for chunk in chunks:
        assert 1 <= chunk.q <= capacity, chunk
        assert chunk.src in supply, chunk
        assert chunk.dst in demand, chunk
        used_supply[chunk.src] = used_supply.get(chunk.src, 0) + chunk.q
        used_demand[chunk.dst] = used_demand.get(chunk.dst, 0) + chunk.q
    for src, q in used_supply.items():
        assert q <= supply[src], (src, q, supply[src])
    for dst, q in used_demand.items():
        assert q <= demand[dst], (dst, q, demand[dst])
    assert sum(used_supply.values()) == sum(supply.values()), (used_supply, supply)
    assert sum(used_demand.values()) == sum(demand.values()), (used_demand, demand)
