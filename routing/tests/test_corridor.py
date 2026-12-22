import numpy as np
import pytest

from routing.engine.corridor import add_start_pump, find_corridor_stations
from routing.engine.geo import haversine_miles
from routing.engine.types import Route, Station, StationTable
from routing.exceptions import InfeasibleRouteError
from routing.tests.station_factory import corridor_station

MILES_PER_DEGREE_LAT = 69.05


def east_west_route() -> Route:
    """A straight route along latitude 40, from longitude -100 to -90 (about 530 miles)."""
    lon = np.linspace(-100.0, -90.0, 201)
    points = np.column_stack((np.full_like(lon, 40.0), lon))
    miles = float(
        haversine_miles(points[:-1, 0], points[:-1, 1], points[1:, 0], points[1:, 1]).sum()
    )
    return Route(distance_miles=miles, points=points)


def table(*coordinates: tuple[float, float]) -> StationTable:
    stations = tuple(
        Station(i, f"S{i}", "I-80", "Town", "NE", lat, lon, 3.0)
        for i, (lat, lon) in enumerate(coordinates)
    )
    return StationTable(
        stations=stations,
        lat=np.array([s.lat for s in stations]),
        lon=np.array([s.lon for s in stations]),
        dataset_version="test",
    )


def test_station_on_the_route_gets_its_route_mile_and_no_detour() -> None:
    route = east_west_route()

    [found] = find_corridor_stations(route, table((40.0, -95.0)))

    # Route samples are 0.5 mi apart, so the nearest one can be up to 0.25 mi away.
    assert found.route_mile == pytest.approx(route.distance_miles / 2, abs=0.25)
    assert found.detour_miles <= 2 * 0.25 * 1.3


def test_detour_is_twice_the_offset_times_the_road_factor() -> None:
    five_miles_north = 40.0 + 5 / MILES_PER_DEGREE_LAT

    [found] = find_corridor_stations(east_west_route(), table((five_miles_north, -95.0)))

    assert found.detour_miles == pytest.approx(2 * 5 * 1.3, abs=0.2)


def test_stations_outside_the_corridor_are_left_out() -> None:
    fifteen_miles_north = 40.0 + 15 / MILES_PER_DEGREE_LAT
    beyond_the_start = (40.0, -101.0)  # about 53 miles west of the start

    assert (
        find_corridor_stations(
            east_west_route(), table((fifteen_miles_north, -95.0), beyond_the_start)
        )
        == []
    )


def test_stations_come_back_in_route_order() -> None:
    found = find_corridor_stations(
        east_west_route(), table((40.0, -91.0), (40.0, -99.0), (40.0, -95.0))
    )

    assert [s.station.lon for s in found] == [-99.0, -95.0, -91.0]


def test_a_station_just_before_the_start_maps_to_mile_zero() -> None:
    [found] = find_corridor_stations(east_west_route(), table((40.0, -100.05)))

    assert found.route_mile == 0.0


def test_empty_station_table_gives_no_candidates() -> None:
    assert find_corridor_stations(east_west_route(), table()) == []


def test_start_pump_is_the_cheapest_station_near_the_start_moved_to_mile_zero() -> None:
    cheap_nearby = corridor_station(4.0, 3.10, detour_miles=6.0)  # 4 + 3 = 7 road miles away
    stations = [corridor_station(1.0, 3.50), cheap_nearby, corridor_station(30.0, 2.00)]

    [pump, *rest] = add_start_pump(stations)

    assert pump.station == cheap_nearby.station
    assert (pump.route_mile, pump.detour_miles) == (0.0, 0.0)
    assert rest == stations


def test_no_station_near_the_start_raises_infeasible_route_error() -> None:
    # 8 route miles plus a 3-mile one-way detour is 11 miles, past the 10-mile limit.
    with pytest.raises(InfeasibleRouteError, match="within 10 miles of the start"):
        add_start_pump([corridor_station(8.0, 3.0, detour_miles=6.0), corridor_station(40.0, 3.0)])
