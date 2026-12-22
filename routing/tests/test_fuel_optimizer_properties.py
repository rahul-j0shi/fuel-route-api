"""Check the optimizer against brute force on thousands of small random routes.

The brute-force oracle tries every set of stops. For a fixed set, the route becomes a
straight line with no detours (each leg already includes them), and on a straight line the
classic greedy is known to be exact. The cheapest result over all sets is the true optimum.
"""

import itertools
import math
from collections.abc import Sequence

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from routing.engine.fuel_optimizer import optimize_fuel_stops
from routing.engine.types import CorridorStation
from routing.exceptions import InfeasibleRouteError
from routing.tests.greedy_reference import greedy_fuel_stops
from routing.tests.station_factory import corridor_station

PRICES = [2.5, 3.0, 3.0, 3.5, 4.0]  # repeated values force ties
DETOURS = [0.0, 0.0, 2.0, 10.0, 25.0]


def exhaustive_cost(
    stations: Sequence[CorridorStation], route_miles: float, start_fuel: float
) -> float:
    """Return the cheapest cost over every set of stops, or inf if no set works."""
    best = math.inf
    # Same visiting order as the optimizer: by route mile, and cheapest first at the same mile.
    ordered = sorted(
        stations,
        key=lambda s: (s.route_mile, s.station.price_per_gallon_usd, s.station.opis_id),
    )
    for size in range(len(ordered) + 1):
        for chosen in itertools.combinations(ordered, size):
            line, position = [], 0.0
            previous_mile, previous_half_detour = 0.0, 0.0
            for stop in chosen:
                half = stop.detour_miles / 2
                position += stop.route_mile - previous_mile + previous_half_detour + half
                line.append(corridor_station(position, stop.station.price_per_gallon_usd))
                previous_mile, previous_half_detour = stop.route_mile, half
            length = position + (route_miles - previous_mile) + previous_half_detour
            try:
                best = min(best, greedy_fuel_stops(line, length, start_fuel_gallons=start_fuel))
            except InfeasibleRouteError:
                continue
    return best


def optimizer_cost(
    stations: Sequence[CorridorStation], route_miles: float, start_fuel: float
) -> float:
    try:
        return optimize_fuel_stops(
            stations, route_miles, start_fuel_gallons=start_fuel
        ).total_cost_usd
    except InfeasibleRouteError:
        return math.inf


random_routes = st.integers(min_value=100, max_value=1600).flatmap(
    lambda route_miles: st.tuples(
        st.just(float(route_miles)),
        st.lists(
            st.tuples(
                st.one_of(st.just(0), st.integers(min_value=0, max_value=route_miles)),
                st.sampled_from(PRICES),
                st.sampled_from(DETOURS),
            ),
            max_size=7,
        ),
        st.sampled_from([0.0, 5.0, 20.0, 50.0]),  # 0 is the real case: empty, pump at mile 0
    )
)


@settings(max_examples=400, deadline=None)
@given(random_routes)
def test_optimizer_matches_brute_force(case: tuple[float, list, float]) -> None:
    route_miles, raw_stations, start_fuel = case
    stations = [corridor_station(mile, price, detour) for mile, price, detour in raw_stations]

    expected = exhaustive_cost(stations, route_miles, start_fuel)
    actual = optimizer_cost(stations, route_miles, start_fuel)

    if math.isinf(expected):
        assert math.isinf(actual)
    else:
        assert actual == pytest.approx(expected, abs=1e-6)


@settings(max_examples=400, deadline=None)
@given(random_routes)
def test_optimizer_matches_greedy_when_there_are_no_detours(
    case: tuple[float, list, float],
) -> None:
    route_miles, raw_stations, start_fuel = case
    stations = [corridor_station(mile, price) for mile, price, _ in raw_stations]

    try:
        expected = greedy_fuel_stops(stations, route_miles, start_fuel_gallons=start_fuel)
    except InfeasibleRouteError:
        expected = math.inf
    actual = optimizer_cost(stations, route_miles, start_fuel)

    if math.isinf(expected):
        assert math.isinf(actual)
    else:
        assert actual == pytest.approx(expected, abs=1e-6)


def test_brute_force_oracle_finds_130_on_the_brief_example() -> None:
    # Guards the oracle itself: it must find the known answer, not just agree with the code.
    stations = [corridor_station(400, 3.0), corridor_station(450, 4.0), corridor_station(600, 2.5)]

    assert exhaustive_cost(stations, 1000, start_fuel=50) == pytest.approx(130.0)
