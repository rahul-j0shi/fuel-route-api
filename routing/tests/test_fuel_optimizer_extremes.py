"""Boundaries, limits and large inputs for the optimizer."""

import random
import time

import pytest

from routing.engine.fuel_optimizer import optimize_fuel_stops
from routing.exceptions import InfeasibleRouteError
from routing.tests.station_factory import corridor_station

FULL_TANK_GALLONS = 50.0  # these tests check the planner itself, so most start full


def test_no_stations_and_a_route_within_range_needs_no_stops() -> None:
    plan = optimize_fuel_stops([], route_miles=500, start_fuel_gallons=FULL_TANK_GALLONS)

    assert plan.stops == ()
    assert plan.gallons_end == pytest.approx(0.0)


def test_no_stations_and_a_route_beyond_range_is_infeasible() -> None:
    with pytest.raises(InfeasibleRouteError):
        optimize_fuel_stops([], route_miles=500.01, start_fuel_gallons=FULL_TANK_GALLONS)


def test_a_tiny_route_needs_no_stops() -> None:
    plan = optimize_fuel_stops(
        [corridor_station(0.05, 3.0)], route_miles=0.1, start_fuel_gallons=FULL_TANK_GALLONS
    )

    assert plan.stops == ()
    assert plan.gallons_burned == pytest.approx(0.01)


def test_a_leg_one_hundredth_of_a_mile_too_long_is_infeasible() -> None:
    with pytest.raises(InfeasibleRouteError):
        optimize_fuel_stops(
            [corridor_station(500, 3.0)], route_miles=1000.01, start_fuel_gallons=FULL_TANK_GALLONS
        )


def test_a_leg_of_exactly_500_miles_is_feasible() -> None:
    plan = optimize_fuel_stops(
        [corridor_station(500, 3.0)], route_miles=1000, start_fuel_gallons=FULL_TANK_GALLONS
    )

    assert plan.max_leg_miles == pytest.approx(500.0)
    assert plan.gallons_end == pytest.approx(0.0, abs=1e-9)


def test_a_detour_that_pushes_a_leg_past_500_miles_makes_the_station_unusable() -> None:
    # The station is at mile 500, but reaching it needs one extra mile each way.
    with pytest.raises(InfeasibleRouteError):
        optimize_fuel_stops(
            [corridor_station(500, 3.0, detour_miles=2.0)],
            route_miles=1000,
            start_fuel_gallons=FULL_TANK_GALLONS,
        )


def test_start_fuel_above_tank_size_is_capped_at_a_full_tank() -> None:
    plan = optimize_fuel_stops([], route_miles=500, start_fuel_gallons=999)

    assert plan.gallons_start == pytest.approx(50.0)


def test_starting_empty_needs_a_station_at_the_start() -> None:
    with pytest.raises(InfeasibleRouteError):
        optimize_fuel_stops([corridor_station(1, 3.0)], route_miles=300, start_fuel_gallons=0)


def test_stations_before_the_start_or_after_the_finish_are_ignored() -> None:
    stations = [corridor_station(-5, 1.0), corridor_station(400, 3.0), corridor_station(805, 1.0)]

    plan = optimize_fuel_stops(stations, route_miles=800, start_fuel_gallons=FULL_TANK_GALLONS)

    assert [stop.station.route_mile for stop in plan.stops] == [400]


def test_extreme_prices_still_give_a_consistent_plan() -> None:
    # 20 gal left at mile 300: fill 30 gal of almost free fuel (reach mile 800), then buy
    # only the 20 gal still needed at the $999 station.
    stations = [corridor_station(300, 0.001), corridor_station(600, 999.0)]

    plan = optimize_fuel_stops(stations, route_miles=1000, start_fuel_gallons=FULL_TANK_GALLONS)

    assert [round(stop.gallons_purchased, 6) for stop in plan.stops] == [30.0, 20.0]
    assert plan.total_cost_usd == pytest.approx(30 * 0.001 + 20 * 999.0)


def test_many_identical_stations_give_one_stop() -> None:
    stations = [corridor_station(450, 3.0) for _ in range(200)]

    plan = optimize_fuel_stops(stations, route_miles=900, start_fuel_gallons=FULL_TANK_GALLONS)

    assert len(plan.stops) == 1


def test_a_coast_to_coast_route_with_5000_stations_plans_fast() -> None:
    # Far denser than a real corridor. Like the real data, stations cluster in towns
    # (here 400 towns), and stations in the same town share one location.
    rng = random.Random(7)
    towns = [(rng.uniform(0, 2800), rng.uniform(0, 20)) for _ in range(400)]
    stations = []
    for _ in range(5000):
        town_mile, town_detour_miles = rng.choice(towns)
        stations.append(corridor_station(town_mile, rng.uniform(2.7, 6.4), town_detour_miles))

    started = time.perf_counter()
    plan = optimize_fuel_stops(stations, route_miles=2800, start_fuel_gallons=FULL_TANK_GALLONS)
    elapsed_s = time.perf_counter() - started

    assert plan.max_leg_miles <= 500 + 1e-6
    assert plan.gallons_start + plan.gallons_purchased - plan.gallons_burned == pytest.approx(
        plan.gallons_end, abs=1e-6
    )
    assert elapsed_s < 2.0
