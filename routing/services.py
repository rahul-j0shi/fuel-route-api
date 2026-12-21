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
from routing.engine.types import FuelPlan, Place
from routing.exceptions import InvalidQueryError
from routing.geocoding import resolve_place
from routing.selectors import get_station_table

SAME_PLACE_MILES = 1.0
# About 100 m. Keeps the returned line light (a few thousand points coast to coast)
# while looking the same on a map. Planning always uses the full route.
GEOMETRY_SIMPLIFY_DEGREES = 0.001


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
        cached_plan: RoutePlan | None = cache.get(key)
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

    with timer.stage("routing"):
        route = fetch_route(start.place, finish.place)

    with timer.stage("corridor"):
        candidates = find_corridor_stations(route, table)

    with timer.stage("optimize"):
        fuel_plan = optimize_fuel_stops(candidates, route.distance_miles)

    with timer.stage("geometry"):
        geometry = _simplify_geometry(route.points)

    plan = RoutePlan(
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
        geocoding_api_calls=geocoding_api_calls,
        timings_ms=timer.finish(),
    )
    cache.set(key, plan, settings.ROUTE_CACHE_TTL_S)
    return plan


def _cache_key(start: Place, finish: Place, dataset_version: str) -> str:
    text = f"{start.lat:.5f},{start.lon:.5f}|{finish.lat:.5f},{finish.lon:.5f}"
    return f"route-plan:v1:{dataset_version}:{hashlib.sha256(text.encode()).hexdigest()}"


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
