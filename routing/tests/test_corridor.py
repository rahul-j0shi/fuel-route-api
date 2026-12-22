import numpy as np
import pytest

from routing.engine.corridor import find_corridor_stations, find_start_fill
from routing.engine.geo import haversine_miles
from routing.engine.types import Place, Route, Station, StationTable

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


def priced_table(*stations: tuple[float, float, float]) -> StationTable:
    """Stations as (lat, lon, price)."""
    rows = tuple(
        Station(i, f"S{i}", "I-80", "Town", "NE", lat, lon, price)
        for i, (lat, lon, price) in enumerate(stations)
    )
    return StationTable(
        stations=rows,
        lat=np.array([s.lat for s in rows]),
        lon=np.array([s.lon for s in rows]),
        dataset_version="test",
    )


def test_start_fill_is_priced_at_the_nearest_station_and_added_at_mile_zero() -> None:
    start = Place("Start", "NE", 40.0, -100.0)
    near_but_pricey = (40.0, -99.9, 3.80)  # about 5 miles away
    far_but_cheap = (40.0, -99.0, 2.90)  # about 53 miles away

    fill = find_start_fill(priced_table(far_but_cheap, near_but_pricey), start)

    assert fill.station.price_per_gallon_usd == 3.80
    assert (fill.route_mile, fill.detour_miles) == (0.0, 0.0)


def test_start_fill_takes_the_cheapest_of_stations_at_the_same_nearest_spot() -> None:
    start = Place("Start", "NE", 40.0, -100.0)

    fill = find_start_fill(priced_table((40.0, -99.9, 3.80), (40.0, -99.9, 3.20)), start)

    assert fill.station.price_per_gallon_usd == 3.20
