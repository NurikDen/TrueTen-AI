import unittest

from scooter.graph import Graph
from scooter.model import planner_view
from scooter.planner import decode_stops, solve_plan

from helpers import load_entry, sample_entries


class DecoderTests(unittest.TestCase):
    def test_merged_stops_are_integers_and_load_safe(self):
        for entry in sample_entries(8):
            case = load_entry(entry)
            view = planner_view(case)
            graph = Graph(view)
            plan, problem, _ = solve_plan(view, graph, budget_s=0.0, use_sa=False)
            decoded = decode_stops(problem, plan)
            for stops in decoded:
                load = 0
                previous_station = None
                for stop in stops:
                    self.assertIs(type(stop.pickup), int)
                    self.assertIs(type(stop.drop), int)
                    self.assertGreaterEqual(stop.pickup, 0)
                    self.assertGreaterEqual(stop.drop, 0)
                    self.assertNotEqual(stop.station_id, previous_station)
                    load = load - stop.drop + stop.pickup
                    self.assertGreaterEqual(load, 0)
                    self.assertLessEqual(load, problem.capacity)
                    previous_station = stop.station_id


if __name__ == "__main__":
    unittest.main()
