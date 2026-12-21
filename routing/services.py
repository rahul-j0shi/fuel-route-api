"""Plan one route: the only place that ties geocoding, routing, stations and the optimizer.

Order: cache → resolve places → one routing call → stations near the route → optimizer.
Each step is timed, and every outside call is counted, so the response can prove both.
"""

import dataclasses
import hashlib
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np
import shapely
from django.conf import settings
from django.core.cache import cache

from routing.clients.osrm import fetch_route
from routing.engine.corridor import find_corridor_stations
from routing.engine.fuel_optimizer import optimize_fuel_stops
from routing.engine.geo import haversine_miles
from routing.engine.types import FuelPlan, Place, StationTable
from routing.exceptions import InvalidQueryError
from routing.geocoding import ResolvedPlace, resolve_place
from routing.selectors import get_station_table

SAME_PLACE_MILES = 1.0
# Bump when the cached RoutePlan changes shape or content, so old entries are never served.
CACHE_FORMAT_VERSION = "v2"
# Concurrent identical requests: one computes, the rest wait up to this long for its answer.
SINGLE_FLIGHT_LOCK_S = 20
SINGLE_FLIGHT_POLL_S = 0.02
# About 550 m. Keeps the returned line light (about 600 points and 4.5 KB gzipped coast to
# coast, instead of 35,000 points) and looks the same on a route map. Planning always uses
# the full route.
GEOMETRY_SIMPLIFY_DEGREES = 0.005


@dataclass(frozen=True, slots=True)
class RoutePlan:
    """Everything the API returns for one start/finish pair."""

    start_query: str
    finish_query: str
    start: Place
    finish: Place
    distance_miles: float
    duration_s: float
    geometry_lon_lat: tuple[tuple[float, float], ...]  # simplified, in GeoJSON (lon, lat) order
    fuel_plan: FuelPlan
    candidate_stations: int
    dataset_version: str
    routing_api_calls: int
    geocoding_api_calls: int
    timings_ms: dict[str, float]
    cached: bool = False


class StageTimer:
    """Collect how long each named step takes, in milliseconds."""

    def __init__(self) -> None:
        self.timings_ms: dict[str, float] = {}
        self._started_s = time.perf_counter()

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started_s = time.perf_counter()
        try:
            yield
        finally:
            self.timings_ms[name] = round((time.perf_counter() - started_s) * 1000, 2)

    def finish(self) -> dict[str, float]:
        self.timings_ms["total"] = round((time.perf_counter() - self._started_s) * 1000, 2)
        return self.timings_ms


def plan_route(start_query: str, finish_query: str) -> RoutePlan:
    """Return the route and the cheapest fuel plan between two places in the USA.

    A repeated request is answered from the cache with no outside calls.

    Raises:
        FuelRouteError: Any subclass, for bad input, unknown places, no route, a gap in
            station coverage, missing station data, or a failing routing service.
    """
    timer = StageTimer()
    with timer.stage("stations"):
        table = get_station_table()

    # Places resolve offline in well under a millisecond, so we resolve first and key the
    # cache on where the places are. "Los Angeles, CA" and "los angeles, california" share it.
    with timer.stage("geocode"):
        start = resolve_place(start_query)
        finish = resolve_place(finish_query)
    _check_not_same_place(start.place, finish.place)
    geocoding_api_calls = int(start.used_geocoder) + int(finish.used_geocoder)

    key = _cache_key(start.place, finish.place, table.dataset_version)
    with timer.stage("cache"):
        cached_plan = _cached_or_wait_for_other_request(key)
    if cached_plan is not None:
        return dataclasses.replace(
            cached_plan,
            start_query=start_query,
            finish_query=finish_query,
            cached=True,
            routing_api_calls=0,
            geocoding_api_calls=geocoding_api_calls,
            timings_ms=timer.finish(),
        )
    try:
        plan = _compute_plan(start_query, finish_query, start, finish, table, timer)
        plan = dataclasses.replace(plan, geocoding_api_calls=geocoding_api_calls)
        cache.set(key, plan, settings.ROUTE_CACHE_TTL_S)
    finally:
        cache.delete(_lock_key(key))
    return plan


def _cached_or_wait_for_other_request(key: str) -> "RoutePlan | None":
    """Return the cached plan, or None if this request should compute it.

    If another request is already computing the same route, wait for its result instead of
    calling OSRM again. This keeps "one routing call" true under load, and respects the
    public OSRM server's one-request-per-second policy. If that request fails, the lock
    is released and this request computes the plan itself.
    """
    lock_key = _lock_key(key)
    deadline_s = time.monotonic() + SINGLE_FLIGHT_LOCK_S
    while True:
        plan: RoutePlan | None = cache.get(key)
        if plan is not None:
            return plan
        if cache.add(lock_key, "computing", SINGLE_FLIGHT_LOCK_S):
            return None  # we hold the lock: compute it
        if time.monotonic() > deadline_s:
            return None  # the other request is stuck; do not wait forever
        time.sleep(SINGLE_FLIGHT_POLL_S)


def _lock_key(key: str) -> str:
    return f"{key}:lock"


def _compute_plan(
    start_query: str,
    finish_query: str,
    start: ResolvedPlace,
    finish: ResolvedPlace,
    table: StationTable,
    timer: StageTimer,
) -> RoutePlan:
    """Make the one routing call, find nearby stations and pick the cheapest stops."""
    with timer.stage("routing"):
        route = fetch_route(start.place, finish.place)

    with timer.stage("corridor"):
        candidates = find_corridor_stations(route, table)

    with timer.stage("optimize"):
        fuel_plan = optimize_fuel_stops(candidates, route.distance_miles)

    with timer.stage("geometry"):
        geometry = _simplify_geometry(route.points)

    return RoutePlan(
        start_query=start_query,
        finish_query=finish_query,
        start=start.place,
        finish=finish.place,
        distance_miles=route.distance_miles,
        duration_s=route.duration_s,
        geometry_lon_lat=geometry,
        fuel_plan=fuel_plan,
        candidate_stations=len(candidates),
        dataset_version=table.dataset_version,
        routing_api_calls=1,
        geocoding_api_calls=0,  # the caller sets this: it did the geocoding
        timings_ms=timer.finish(),
    )


def _cache_key(start: Place, finish: Place, dataset_version: str) -> str:
    text = f"{start.lat:.5f},{start.lon:.5f}|{finish.lat:.5f},{finish.lon:.5f}"
    digest = hashlib.sha256(text.encode()).hexdigest()
    return f"route-plan:{CACHE_FORMAT_VERSION}:{dataset_version}:{digest}"


def _check_not_same_place(start: Place, finish: Place) -> None:
    miles = float(
        haversine_miles(
            np.array(start.lat), np.array(start.lon), np.array(finish.lat), np.array(finish.lon)
        )
    )
    if miles < SAME_PLACE_MILES:
        raise InvalidQueryError(
            f"Start and finish are the same place ({start.label}). Pick two different places."
        )


def _simplify_geometry(points: np.ndarray) -> tuple[tuple[float, float], ...]:
    line = shapely.LineString(points[:, ::-1])  # (lat, lon) -> (lon, lat)
    simplified = line.simplify(GEOMETRY_SIMPLIFY_DEGREES, preserve_topology=False)
    return tuple((round(lon, 5), round(lat, 5)) for lon, lat in simplified.coords)
