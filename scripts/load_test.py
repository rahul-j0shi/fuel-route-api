"""Fire many requests at a running API and report throughput and latency percentiles.

Usage: uv run python scripts/load_test.py --scenario cached --concurrency 50 --requests 2000

Scenarios:
  cached   the same trip again and again (served from the cache)
  cold     a different trip every time (full planning work; use with scripts/fake_osrm.py)
  errors   bad inputs (validation and place lookup only)
  mixed    80% cached, 15% cold, 5% errors, like real traffic
"""

import argparse
import itertools
import random
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

CITIES = [
    "New York, NY", "Los Angeles, CA", "Chicago, IL", "Houston, TX", "Phoenix, AZ",
    "Philadelphia, PA", "San Antonio, TX", "San Diego, CA", "Dallas, TX", "Jacksonville, FL",
    "Austin, TX", "Columbus, OH", "Charlotte, NC", "Indianapolis, IN", "Seattle, WA",
    "Denver, CO", "Nashville, TN", "Oklahoma City, OK", "El Paso, TX", "Boston, MA",
    "Portland, OR", "Las Vegas, NV", "Memphis, TN", "Louisville, KY", "Baltimore, MD",
    "Milwaukee, WI", "Albuquerque, NM", "Tucson, AZ", "Fresno, CA", "Atlanta, GA",
    "Kansas City, MO", "Omaha, NE", "Miami, FL", "Minneapolis, MN", "Tulsa, OK",
    "Cleveland, OH", "Wichita, KS", "New Orleans, LA", "Salt Lake City, UT", "Boise, ID",
]  # fmt: skip
BAD_INPUTS = [
    {"start": "Springfield", "finish": "Dallas, TX"},
    {"start": "Toronto, ON", "finish": "Dallas, TX"},
    {"start": "Dallas, TX"},
    {"start": "' OR 1=1 --", "finish": "<script>"},
]


def percentile(sorted_values: list[float], fraction: float) -> float:
    return sorted_values[min(len(sorted_values) - 1, round(fraction * (len(sorted_values) - 1)))]


def build_requests(scenario: str, count: int) -> list[dict[str, str]]:
    trips = [
        {"start": a, "finish": b} for a, b in itertools.permutations(CITIES, 2)
    ]  # 1,560 distinct trips
    random.Random(1).shuffle(trips)
    cached = {"start": "New York, NY", "finish": "Los Angeles, CA"}
    if scenario == "cached":
        return [cached] * count
    if scenario == "cold":
        return [trips[i % len(trips)] for i in range(count)]
    if scenario == "errors":
        return [BAD_INPUTS[i % len(BAD_INPUTS)] for i in range(count)]
    rng = random.Random(2)
    cold = iter(trips * (count // len(trips) + 1))
    return [
        cached if r < 0.80 else next(cold) if r < 0.95 else rng.choice(BAD_INPUTS)
        for r in (rng.random() for _ in range(count))
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--scenario", choices=["cached", "cold", "errors", "mixed"], default="cached"
    )
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--requests", type=int, default=1000)
    args = parser.parse_args()

    requests = build_requests(args.scenario, args.requests)
    limits = httpx.Limits(
        max_connections=args.concurrency, max_keepalive_connections=args.concurrency
    )
    client = httpx.Client(base_url=args.base_url, timeout=30, limits=limits)
    client.get("/api/v1/route", params=requests[0])  # make sure the first trip is cached/warm

    def call(params: dict[str, str]) -> tuple[int, float]:
        started = time.perf_counter()
        try:
            status = client.get("/api/v1/route", params=params).status_code
        except httpx.HTTPError:
            status = 0  # connection failed: counted separately, never hidden
        return status, (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(call, requests))
    elapsed_s = time.perf_counter() - started

    latencies = sorted(ms for _, ms in results)
    statuses = Counter(status for status, _ in results)
    print(
        f"{args.scenario:<7} c={args.concurrency:<3} n={len(results):<5} "
        f"{len(results) / elapsed_s:8.0f} req/s | p50 {statistics.median(latencies):7.1f} ms "
        f"p95 {percentile(latencies, 0.95):7.1f} p99 {percentile(latencies, 0.99):7.1f} "
        f"max {latencies[-1]:7.1f} | statuses {dict(sorted(statuses.items()))}"
    )


if __name__ == "__main__":
    main()
