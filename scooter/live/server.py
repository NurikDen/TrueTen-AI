"""Standard-library live demo server with real-time road blocking."""

import argparse
import json
import threading
import time as clock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from ..config import CASES_DIR, REPO_ROOT
from ..model import load_case
from ..planner import budget_for
from ..sim import Simulation


def resolve_case(case_id: str) -> Path:
    candidate = Path(case_id)
    if candidate.exists():
        return candidate
    direct = CASES_DIR / f"{case_id}.json"
    if direct.exists():
        return direct
    raise FileNotFoundError(f"case not found: {case_id}")


class LiveController:
    def __init__(self, case_id: str, speed: float = 10.0, budget: float | None = None,
                 seed: str = "live"):
        self.lock = threading.RLock()
        self.speed = float(speed)
        self.playing = False
        self._play_thread = None
        self.seed = seed
        self.budget = budget
        self.case_path = resolve_case(case_id)
        self.case = load_case(self.case_path)
        self.simulation = self._build()
        self.injected = []

    def _build(self):
        budget = self.budget
        if budget is None:
            budget = budget_for(self.case.get("difficulty", "unknown"))
        return Simulation(self.case, budget_s=budget, seed_salt=self.seed, use_sa=True)

    def reset(self, case_id: str | None = None):
        with self.lock:
            self.playing = False
            if case_id:
                self.case_path = resolve_case(case_id)
                self.case = load_case(self.case_path)
            self.simulation = self._build()
            self.injected = []
            return self.case_payload()

    def case_payload(self):
        with self.lock:
            return {
                "case": self.case,
                "case_id": self.case["id"],
                "deadline_minutes": self.case["deadline_minutes"],
                "sim_time": self.simulation.time,
                "tier_counts": dict(self.simulation.tier_counts),
            }

    def state_payload(self):
        with self.lock:
            state = self.simulation.state()
            state["case_id"] = self.case["id"]
            state["deadline_minutes"] = self.case["deadline_minutes"]
            state["playing"] = self.playing
            state["speed"] = self.speed
            state["injected"] = list(self.injected)
            state["tier_counts"] = dict(self.simulation.tier_counts)
            return state

    def step(self, dt: float):
        with self.lock:
            if self.playing and self._play_thread is None:
                self._start_play()
            target = min(float(self.case["deadline_minutes"]), self.simulation.time + float(dt))
            self.simulation.advance_to(target)
            if self.simulation.time >= self.case["deadline_minutes"] - 1e-9:
                self.playing = False
                self.simulation.run_to_end()
            return self.state_payload()

    def play(self, speed: float | None = None):
        with self.lock:
            if speed is not None:
                self.speed = max(0.1, float(speed))
            self.playing = True
            if self._play_thread is None or not self._play_thread.is_alive():
                self._start_play()
            return self.state_payload()

    def _start_play(self):
        self._play_thread = threading.Thread(target=self._play_loop, daemon=True)
        self._play_thread.start()

    def _play_loop(self):
        last = clock.perf_counter()
        while True:
            clock.sleep(0.04)
            with self.lock:
                if not self.playing:
                    self._play_thread = None
                    return
                now = clock.perf_counter()
                elapsed = now - last
                last = now
                target = min(float(self.case["deadline_minutes"]),
                             self.simulation.time + elapsed * self.speed)
                self.simulation.advance_to(target)
                if self.simulation.time >= self.case["deadline_minutes"] - 1e-9:
                    self.playing = False
                    self.simulation.run_to_end()
                    self._play_thread = None
                    return

    def pause(self):
        with self.lock:
            self.playing = False
            self._play_thread = None
            return self.state_payload()

    def block(self, edge_ids):
        with self.lock:
            ids = [edge_id for edge_id in edge_ids
                   if edge_id in self.simulation.graph.edges]
            if not ids:
                raise ValueError("no known edge ids")
            minute = round(self.simulation.time, 6)
            self.injected.append({"at_minute": minute, "edge_ids": ids})
            self.simulation.inject_event(minute, ids)
            return self.state_payload()

    def solution_payload(self):
        with self.lock:
            return {
                "solution": self.simulation.solution(),
                "reroutes": self.simulation.reroute_log(),
                "injected": list(self.injected),
                "metrics": self.simulation.metrics(),
                "tier_counts": dict(self.simulation.tier_counts),
            }


class LiveHandler(BaseHTTPRequestHandler):
    controller: LiveController
    root: Path

    def log_message(self, format, *args):
        pass

    def _json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = (self.root / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/case":
            self._json(self.controller.case_payload())
        elif path == "/state":
            self._json(self.controller.state_payload())
        elif path == "/solution":
            self._json(self.controller.solution_payload())
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = self._body()
            if path == "/step":
                self._json(self.controller.step(payload.get("dt", 1.0)))
            elif path == "/play":
                self._json(self.controller.play(payload.get("speed")))
            elif path == "/pause":
                self._json(self.controller.pause())
            elif path == "/block":
                self._json(self.controller.block(payload.get("edge_ids", [])))
            elif path == "/reset":
                self._json(self.controller.reset(payload.get("case_id")))
            else:
                self._json({"error": "not found"}, 404)
        except Exception as error:
            self._json({"error": f"{type(error).__name__}: {error}"}, 400)


def create_server(controller: LiveController, host="127.0.0.1", port=0):
    handler = type("BoundLiveHandler", (LiveHandler,), {
        "controller": controller,
        "root": Path(__file__).resolve().parent,
    })
    return ThreadingHTTPServer((host, port), handler)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--speed", type=float, default=10.0)
    parser.add_argument("--budget", type=float, default=None)
    args = parser.parse_args(argv)
    controller = LiveController(args.case, speed=args.speed, budget=args.budget)
    server = create_server(controller, args.host, args.port)
    host, port = server.server_address[:2]
    print(f"live demo: http://{host}:{port}/ (case={controller.case['id']})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
