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

from routing.clients.osrm import decode_route, fetch_route
from routing.engine.corridor import find_corridor_stations, find_start_fill
from routing.engine.fuel_optimizer import optimize_fuel_stops
from routing.engine.geo import haversine_miles
from routing.engine.types import FuelPlan, Place, StationTable
from routing.exceptions import InvalidQueryError
from routing.geocoding import resolve_place
from routing.selectors import get_station_table

SAME_PLACE_MILES = 1.0
# Bump when the cached RoutePlan changes shape or content, so old entries are never served.
CACHE_FORMAT_VERSION = "v4"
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
    geometry_lon_lat: tuple[tuple[float, float], ...]  # simplified, in GeoJSON (lon, lat) order
    fuel_plan: FuelPlan  # the first stop is the start fill, at route mile 0
    start_fill_source_miles: float  # how far the station that prices the start fill is
    routing_api_calls: int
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
    _check_not_same_place(start, finish)

    key = _cache_key(start, finish, table.dataset_version)
    with timer.stage("cache"):
        cached_plan: RoutePlan | None = cache.get(key)
    if cached_plan is not None:
        return dataclasses.replace(
            cached_plan,
            start_query=start_query,
            finish_query=finish_query,
            cached=True,
            routing_api_calls=0,
            timings_ms=timer.finish(),
        )
    plan = _compute_plan(start_query, finish_query, start, finish, table, timer)
    cache.set(key, plan, settings.ROUTE_CACHE_TTL_S)
    return plan


def _compute_plan(
    start_query: str,
    finish_query: str,
    start: Place,
    finish: Place,
    table: StationTable,
    timer: StageTimer,
) -> RoutePlan:
    """Make the one routing call, find nearby stations and pick the cheapest stops."""
    with timer.stage("routing"):
        osrm_answer = fetch_route(start, finish)

    with timer.stage("decode"):
        route = decode_route(osrm_answer)

    with timer.stage("corridor"):
        candidates = [find_start_fill(table, start), *find_corridor_stations(route, table)]

    with timer.stage("optimize"):
        fuel_plan = optimize_fuel_stops(candidates, route.distance_miles)

    with timer.stage("geometry"):
        geometry = _simplify_geometry(route.points)

    price_source = fuel_plan.stops[0].station.station

    return RoutePlan(
        start_query=start_query,
        finish_query=finish_query,
        start=start,
        finish=finish,
        distance_miles=route.distance_miles,
        geometry_lon_lat=geometry,
        fuel_plan=fuel_plan,
        start_fill_source_miles=_miles_between(start, price_source.lat, price_source.lon),
        routing_api_calls=1,
        timings_ms=timer.finish(),
    )


def _cache_key(start: Place, finish: Place, dataset_version: str) -> str:
    text = f"{start.lat:.5f},{start.lon:.5f}|{finish.lat:.5f},{finish.lon:.5f}"
    digest = hashlib.sha256(text.encode()).hexdigest()
    return f"route-plan:{CACHE_FORMAT_VERSION}:{dataset_version}:{digest}"


def _miles_between(place: Place, lat: float, lon: float) -> float:
    return float(
        haversine_miles(np.array(place.lat), np.array(place.lon), np.array(lat), np.array(lon))
    )


def _check_not_same_place(start: Place, finish: Place) -> None:
    if _miles_between(start, finish.lat, finish.lon) < SAME_PLACE_MILES:
        raise InvalidQueryError(
            f"Start and finish are the same place ({start.label}). Pick two different places."
        )


def _simplify_geometry(points: np.ndarray) -> tuple[tuple[float, float], ...]:
    line = shapely.LineString(points[:, ::-1])  # (lat, lon) -> (lon, lat)
    simplified = line.simplify(GEOMETRY_SIMPLIFY_DEGREES, preserve_topology=False)
    return tuple((round(lon, 5), round(lat, 5)) for lon, lat in simplified.coords)
