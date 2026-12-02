import math
import random
import unittest

from scooter.graph import Graph
from scooter.model import planner_view
from scooter.routing import astar, cost_function, dijkstra

from helpers import edge_cases, load_entry, manifest_entries, sample_entries


class RoutingTests(unittest.TestCase):
    def test_dijkstra_matches_astar_on_sampled_cases(self):
        rng = random.Random(12345)
        for entry in sample_entries(30):
            case = load_entry(entry)
            graph = Graph(planner_view(case))
            nodes = graph.nodes
            for policy in ("shortest", "fastest"):
                matrices = graph.matrices(policy)
                cost_fn = cost_function(policy)
                for _ in range(8):
                    source = rng.choice(nodes)
                    target = rng.choice(nodes)
                    expected = matrices.km(source, target), matrices.minutes(source, target)
                    result = astar(graph, source, target, cost_fn, graph.heuristic(policy, target))
                    if not math.isfinite(expected[0]):
                        self.assertIsNone(result)
                        continue
                    self.assertIsNotNone(result)
                    cost, route = result
                    if policy == "shortest":
                        self.assertAlmostEqual(cost[0], expected[0], places=6)
                        self.assertAlmostEqual(cost[1], expected[1], places=6)
                    else:
                        self.assertAlmostEqual(cost[0], expected[1], places=6)
                        self.assertAlmostEqual(cost[1], expected[0], places=6)
                    self.assertEqual(graph.path(source, target, policy), route)

    def test_edge_wise_admissibility_on_all_cases(self):
        for entry in manifest_entries():
            case = load_entry(entry)
            graph = Graph(planner_view(case))
            for edge in graph.edges.values():
                source = graph.coords.get(edge.source)
                target = graph.coords.get(edge.target)
                if source is None or target is None:
                    continue
                km = math.hypot(source[0] - target[0], source[1] - target[1])
                self.assertLessEqual(km, edge.km + 1e-9, (case["id"], edge.id))
                self.assertLessEqual(km / graph.max_speed * 60.0, edge.minutes + 1e-9,
                                     (case["id"], edge.id))

    def test_closures_change_paths(self):
        case = load_entry(sample_entries(1, "easy")[0])
        graph = Graph(planner_view(case))
        path = graph.path("n000", "n007")
        self.assertTrue(path)
        before = graph.matrices("shortest")
        graph.close([path[0]])
        after = graph.matrices("shortest")
        self.assertNotIn(path[0], [edge_id for row in after.parents for edge_id in row if edge_id])
        self.assertFalse(graph.is_open(path[0]))
        self.assertNotEqual(id(before), id(after))

    def test_unreachable_returns_none(self):
        case = load_entry(sample_entries(1, "easy")[0])
        graph = Graph(planner_view(case))
        graph.close([edge.id for edge in graph.edges.values() if edge.source == "n000"])
        self.assertIsNone(graph.path("n000", "n007"))
        self.assertIsNone(astar(graph, "n000", "n007", cost_function("shortest"),
                                graph.heuristic("shortest", "n007")))

    def test_no_coordinates_fallback(self):
        case, _, _ = next(item for item in edge_cases() if item[0]["id"] == "edge_single_transfer")
        graph = Graph(case)
        self.assertEqual(graph.coords, {})
        self.assertEqual(graph.heuristic("shortest", "D")("A"), (0.0, 0.0))
        result = astar(graph, "A", "D", cost_function("shortest"), graph.heuristic("shortest", "D"))
        self.assertIsNotNone(result)
        self.assertAlmostEqual(graph.matrices("shortest").km("A", "D"), result[0][0])


if __name__ == "__main__":
    unittest.main()
