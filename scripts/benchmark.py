"""Measure API response times, cold (real OSRM call) and cached. Prints a Markdown table.

Usage: uv run python scripts/benchmark.py [--repeats 20]

Runs in-process through Django's test client, so the numbers are server time without
network noise between you and the API. Needs stations loaded (`manage.py load_stations`).
Cold calls hit the public OSRM server, one per second as its usage policy asks.
"""

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client  # noqa: E402

from routing.geocoding import resolve_place  # noqa: E402
from routing.selectors import get_station_table  # noqa: E402

ROUTES = [
    ("New York, NY", "Los Angeles, CA"),
    ("Miami, FL", "Seattle, WA"),
    ("Dallas, TX", "Atlanta, GA"),
    ("Chicago, IL", "Indianapolis, IN"),
]
OSRM_POLITE_GAP_S = 1.1


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=20, help="cached calls per route")
    repeats = parser.parse_args().repeats

    client = Client(HTTP_HOST="localhost")
    get_station_table()  # load once, as a running server would before its first request
    resolve_place("Dallas, TX")

    print("| Route | Miles | Stops | Cold total | OSRM | Our compute | Cached p50 | Cached p95 |")
    print("|---|---|---|---|---|---|---|---|")
    for start, finish in ROUTES:
        cache.clear()
        started = time.perf_counter()
        response = client.get("/api/v1/route", {"start": start, "finish": finish})
        cold_ms = (time.perf_counter() - started) * 1000
        body = response.json()
        if response.status_code != 200:
            print(f"| {start} → {finish} | failed: {body.get('detail')} |")
            continue
        timings = body["meta"]["timings_ms"]
        compute_ms = cold_ms - timings["routing"]

        cached_ms = []
        for _ in range(repeats):
            started = time.perf_counter()
            client.get("/api/v1/route", {"start": start, "finish": finish})
            cached_ms.append((time.perf_counter() - started) * 1000)

        print(
            f"| {start} → {finish} | {body['route']['distance_miles']:,.0f} "
            f"| {body['summary']['number_of_stops']} | {cold_ms:,.0f} ms "
            f"| {timings['routing']:,.0f} ms | {compute_ms:,.0f} ms "
            f"| {statistics.median(cached_ms):.1f} ms | {percentile(cached_ms, 0.95):.1f} ms |"
        )
        time.sleep(OSRM_POLITE_GAP_S)


if __name__ == "__main__":
    main()
