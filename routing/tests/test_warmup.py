import httpx
import pytest
import respx

from routing.selectors import get_station_table
from routing.warmup import warm_up


def test_warm_up_loads_stations_so_the_first_request_does_not(
    stations: None, osrm: respx.MockRouter
) -> None:
    warm_up()

    assert get_station_table.cache_info().currsize == 1


@pytest.mark.django_db
def test_warm_up_does_not_fail_when_stations_are_not_loaded_yet(osrm: respx.MockRouter) -> None:
    warm_up()  # an empty table only logs a warning

    assert get_station_table.cache_info().currsize == 0


def test_warm_up_opens_the_osrm_connection_without_a_routing_call(
    stations: None, osrm: respx.MockRouter
) -> None:
    head = osrm.routes[-1]  # the HEAD mock from the osrm fixture
    routing = osrm.get(url__startswith="https://router.project-osrm.org/route/")

    warm_up()

    assert head.call_count == 1
    assert routing.call_count == 0


def test_warm_up_ignores_an_unreachable_osrm(stations: None, osrm: respx.MockRouter) -> None:
    osrm.head("https://router.project-osrm.org/").mock(side_effect=httpx.ConnectError("down"))

    warm_up()  # must not raise: startup never depends on OSRM
