import math
import unittest

from scooter.graph import Graph
from scooter.model import planner_view

from helpers import load_entry, sample_entries


class PolicyTests(unittest.TestCase):
    def test_shortest_distance_not_worse_than_fastest(self):
        for entry in sample_entries(25):
            case = load_entry(entry)
            graph = Graph(planner_view(case))
            shortest = graph.matrices("shortest")
            fastest = graph.matrices("fastest")
            for source in graph.nodes:
                for target in graph.nodes:
                    s_km = shortest.km(source, target)
                    f_km = fastest.km(source, target)
                    s_min = shortest.minutes(source, target)
                    f_min = fastest.minutes(source, target)
                    if not math.isfinite(s_km):
                        self.assertFalse(math.isfinite(f_km))
                        continue
                    self.assertLessEqual(s_km, f_km + 1e-9)
                    self.assertLessEqual(f_min, s_min + 1e-9)
                    path_short = shortest.path(source, target)
                    path_fast = fastest.path(source, target)
                    self.assertIsNotNone(path_short)
                    self.assertIsNotNone(path_fast)


if __name__ == "__main__":
    unittest.main()
