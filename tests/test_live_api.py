import json
import threading
import unittest
import urllib.request

from scooter.config import CASES_DIR
from scooter.graph import Graph
from scooter.live.server import LiveController, create_server
from scooter.model import load_case
from scooter.validate import official_evaluate


class LiveApiTests(unittest.TestCase):
    def setUp(self):
        self.controller = LiveController("hard_daytime_s11", speed=50.0)
        self.server = create_server(self.controller, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read().decode("utf-8"))

    def _block_candidate(self):
        simulation = self.controller.simulation
        case = simulation.case
        graph = Graph(case)
        stations = {station["id"]: station["node_id"] for station in case["stations"]}
        chunks = simulation.plan_start.chunks
        node = case["trucks"][0]["start_node_id"]
        path_edges = []
        for event in simulation.plan_start.routes[0]:
            chunk = chunks[event.chunk_id]
            target = stations[chunk.src if event.kind == "P" else chunk.dst]
            path = graph.path(node, target, "shortest")
            if path:
                path_edges.extend(path)
            node = target
        for edge_id in path_edges[1:]:
            edge = graph.edges[edge_id]
            reverse = next((other.id for other in graph.edges.values()
                            if other.source == edge.target and other.target == edge.source), None)
            ids = [edge_id] + ([reverse] if reverse else [])
            probe = Graph(case)
            probe.close(ids)
            if probe.path(edge.source, edge.target, "shortest") is not None:
                return ids
        self.skipTest("no reversible edge with an alternative route")

    def test_block_creates_reroute_and_valid_solution(self):
        self.request("/case")
        state = self.request("/state")
        self.assertEqual(state["time"], 0.0)
        self.request("/step", {"dt": 1.0})
        edge_ids = self._block_candidate()
        blocked = self.request("/block", {"edge_ids": edge_ids})
        self.assertTrue(blocked["injected"])
        for _ in range(10):
            state = self.request("/step", {"dt": 600.0})
            if state["metrics"]["complete"] or state["time"] >= state["deadline_minutes"]:
                break
        payload = self.request("/solution")
        self.assertTrue(payload["solution"]["routes"])
        self.assertTrue(payload["reroutes"]["reroutes"])
        case = load_case(CASES_DIR / "hard_daytime_s11.json")
        case["events"] = list(case["events"]) + payload["injected"]
        evaluation = official_evaluate(case, payload["solution"])
        self.assertTrue(evaluation["complete"])
        self.assertEqual(evaluation["unmet_target"], 0)
        closed = {edge_id for event in payload["injected"] for edge_id in event["edge_ids"]}
        for route in payload["solution"]["routes"]:
            for stop in route["stops"]:
                self.assertTrue(closed.isdisjoint(stop["edge_ids"]))
        self.assertTrue(any(item["truck_id"] == "v0" for item in payload["solution"]["routes"]))


if __name__ == "__main__":
    unittest.main()
