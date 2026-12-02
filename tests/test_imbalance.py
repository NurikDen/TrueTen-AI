import unittest

from scooter.graph import Graph
from scooter.imbalance import chunk_flows, supply_demand, transport_plan, verify_chunks
from scooter.model import planner_view, truck_capacity

from helpers import load_entry, sample_entries


class ImbalanceTests(unittest.TestCase):
    def test_balances_chunks_and_invariant(self):
        for entry in sample_entries(30):
            case = load_entry(entry)
            view = planner_view(case)
            supply, demand = supply_demand(view)
            self.assertEqual(sum(supply.values()), sum(demand.values()))
            graph = Graph(view)
            flows = transport_plan(view, graph, exchange=True)
            chunks = chunk_flows(view, flows)
            verify_chunks(view, chunks)
            self.assertEqual(sum(chunk.q for chunk in chunks), sum(supply.values()))
            capacity = truck_capacity(view)
            self.assertTrue(all(1 <= chunk.q <= capacity for chunk in chunks))
            used_supply = {}
            used_demand = {}
            for chunk in chunks:
                self.assertNotEqual(chunk.src, chunk.dst)
                used_supply[chunk.src] = used_supply.get(chunk.src, 0) + chunk.q
                used_demand[chunk.dst] = used_demand.get(chunk.dst, 0) + chunk.q
            for station, quantity in used_supply.items():
                self.assertLessEqual(quantity, supply[station])
            for station, quantity in used_demand.items():
                self.assertLessEqual(quantity, demand[station])


if __name__ == "__main__":
    unittest.main()
