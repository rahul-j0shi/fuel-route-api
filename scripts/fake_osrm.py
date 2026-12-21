"""A stand-in OSRM server for load tests, so they never hammer the free public server.

Answers every /route request with a recorded real route (New York -> Los Angeles), so each
request does full-size work. Can also add latency or fail on purpose, for chaos runs.

Usage: uv run python scripts/fake_osrm.py [--port 5005] [--delay-ms 0] [--fail-rate 0.0]
Then start the API with OSRM_BASE_URL=http://127.0.0.1:5005
"""

import argparse
import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIXTURE = (
    Path(__file__).resolve().parent.parent / "routing/tests/fixtures/osrm_new_york_los_angeles.json"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to serve Docker")
    parser.add_argument("--port", type=int, default=5005)
    parser.add_argument("--delay-ms", type=float, default=0.0, help="added to every reply")
    parser.add_argument("--fail-rate", type=float, default=0.0, help="share of replies that fail")
    args = parser.parse_args()
    body = FIXTURE.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # keep-alive, like the real server

        def do_HEAD(self) -> None:  # noqa: N802
            self.send_response(400)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            time.sleep(args.delay_ms / 1000)
            if random.random() < args.fail_rate:
                failure = random.choice([500, 503, 429, "garbage", "hang"])
                if failure == "hang":
                    time.sleep(15)  # longer than the API's read timeout
                    return
                payload = b"<html>broken</html>" if failure == "garbage" else b""
                status = 200 if failure == "garbage" else failure
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    print(f"fake OSRM on {args.host}:{args.port} delay={args.delay_ms}ms fail={args.fail_rate}")
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
