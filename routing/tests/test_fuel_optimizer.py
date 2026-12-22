import pytest

from routing.engine.fuel_optimizer import optimize_fuel_stops
from routing.engine.types import FuelPlan
from routing.exceptions import InfeasibleRouteError
from routing.tests.greedy_reference import greedy_fuel_stops
from routing.tests.station_factory import corridor_station

FULL_TANK_GALLONS = 50.0  # these tests check the planner itself, so most start full


def purchases(plan: FuelPlan) -> list[tuple[float, float]]:
    """(route mile, gallons bought) for each stop, rounded for easy reading."""
    return [(stop.station.route_mile, round(stop.gallons_purchased, 6)) for stop in plan.stops]


def brief_example() -> list:
    # A@400 $3.00, B@450 $4.00, C@600 $2.50 on a 1,000-mile route, starting with a full tank.
    return [corridor_station(400, 3.00), corridor_station(450, 4.00), corridor_station(600, 2.50)]


def test_shortcut_trap_costs_130_not_170() -> None:
    # "Fill up at the cheapest station in reach" fills 40 gal at A ($120), then 20 at C ($50).
    # The cheaper plan buys only 10 gal at A, enough to reach C, then 40 gal at C.
    plan = optimize_fuel_stops(
        brief_example(), route_miles=1000, start_fuel_gallons=FULL_TANK_GALLONS
    )

    assert plan.total_cost_usd == pytest.approx(130.0)
    assert purchases(plan) == [(400, 10.0), (600, 40.0)]


def test_per_leg_dp_trap_costs_130_not_160() -> None:
    # A per-leg plan pays for A->C in full (20 gal, $60) and wastes the 10 gal still in the
    # tank at A. The truck arrives at A with 10 gal, so it only needs to buy 10.
    plan = optimize_fuel_stops(
        brief_example(), route_miles=1000, start_fuel_gallons=FULL_TANK_GALLONS
    )

    assert plan.stops[0].fuel_on_arrival_gallons == pytest.approx(10.0)
    assert plan.total_cost_usd == pytest.approx(130.0)


def test_carry_over_trap_costs_280_not_300() -> None:
    # Buying only per leg costs 30 gal at each of A, B and C: $90 + $120 + $90 = $300.
    # Filling the tank at cheap A and buying just 10 gal at pricey B costs $150 + $40 + $90.
    stations = [corridor_station(0, 3.00), corridor_station(300, 4.00), corridor_station(600, 3.00)]

    plan = optimize_fuel_stops(stations, route_miles=900, start_fuel_gallons=0)

    assert plan.total_cost_usd == pytest.approx(280.0)
    assert purchases(plan) == [(0, 50.0), (300, 10.0), (600, 30.0)]


def test_detour_trap_prefers_on_route_station() -> None:
    # The off-route station is 5 cents cheaper, but its 31-mile detour burns about 3 gal.
    on_route = corridor_station(450, 3.40, detour_miles=0)
    off_route = corridor_station(450, 3.35, detour_miles=31.2)

    plan = optimize_fuel_stops(
        [on_route, off_route], route_miles=800, start_fuel_gallons=FULL_TANK_GALLONS
    )

    assert [stop.station for stop in plan.stops] == [on_route]


def test_short_trip_pays_for_every_gallon_it_burns() -> None:
    # The truck starts empty, so a 300-mile trip buys all 30 gallons at the start pump.
    plan = optimize_fuel_stops([corridor_station(0, 3.0), corridor_station(200, 3.5)], 300)

    assert plan.total_cost_usd == pytest.approx(90.0)
    assert plan.gallons_purchased == pytest.approx(plan.gallons_burned)


def test_station_exactly_500_miles_ahead_is_reachable() -> None:
    plan = optimize_fuel_stops(
        [corridor_station(500, 3.0)], route_miles=900, start_fuel_gallons=FULL_TANK_GALLONS
    )

    assert purchases(plan) == [(500, 40.0)]


def test_gap_longer_than_range_raises_infeasible_route_error() -> None:
    stations = [corridor_station(300, 3.0), corridor_station(900, 3.0)]

    with pytest.raises(InfeasibleRouteError) as error:
        optimize_fuel_stops(stations, route_miles=1200, start_fuel_gallons=FULL_TANK_GALLONS)

    assert error.value.extra == {"gap_start_mile": 300.0, "gap_end_mile": 900.0}


def test_equal_cost_plans_prefer_fewer_stops() -> None:
    # Both stations have the same price, so one stop at mile 450 is as cheap as two stops.
    stations = [corridor_station(250, 3.0), corridor_station(450, 3.0)]

    plan = optimize_fuel_stops(stations, route_miles=900, start_fuel_gallons=FULL_TANK_GALLONS)

    assert purchases(plan) == [(450, 40.0)]


def cross_country_example() -> FuelPlan:
    prices = [3.4, 2.9, 3.8, 3.1, 4.2, 2.7, 3.3, 3.9, 3.0, 3.6, 2.8, 3.5]
    stations = [
        corridor_station(120 + 230 * index, price, detour_miles=(index % 3) * 1.5)
        for index, price in enumerate(prices)
    ]
    return optimize_fuel_stops(stations, route_miles=2800, start_fuel_gallons=FULL_TANK_GALLONS)


def test_stop_costs_sum_to_total_cost() -> None:
    plan = cross_country_example()

    assert sum(stop.cost_usd for stop in plan.stops) == pytest.approx(plan.total_cost_usd)
    for stop in plan.stops:
        expected = stop.gallons_purchased * stop.station.station.price_per_gallon_usd
        assert stop.cost_usd == pytest.approx(expected)


def test_gallon_ledger_balances() -> None:
    plan = cross_country_example()

    assert plan.gallons_start + plan.gallons_purchased - plan.gallons_burned == pytest.approx(
        plan.gallons_end, abs=1e-6
    )


def test_no_leg_exceeds_max_range() -> None:
    plan = cross_country_example()

    assert len(plan.stops) >= 5
    assert plan.max_leg_miles <= 500 + 1e-6
    for stop in plan.stops:
        assert stop.fuel_on_arrival_gallons >= -1e-9
        assert stop.fuel_on_arrival_gallons + stop.gallons_purchased <= 50 + 1e-9


def test_greedy_reference_agrees_on_the_brief_example() -> None:
    assert greedy_fuel_stops(
        brief_example(), route_miles=1000, start_fuel_gallons=FULL_TANK_GALLONS
    ) == pytest.approx(130.0)


def test_a_near_station_with_a_long_detour_does_not_hide_an_easy_one() -> None:
    # Found by the property test: both stations are at mile 38, but only one is reachable
    # on the starting 5 gal (50 miles), because the other needs a 25-mile detour.
    stations = [corridor_station(38, 2.5, detour_miles=25.0), corridor_station(38, 2.5)]

    plan = optimize_fuel_stops(stations, route_miles=100, start_fuel_gallons=5)

    assert plan.total_cost_usd == pytest.approx(12.5)
