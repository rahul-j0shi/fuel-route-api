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
