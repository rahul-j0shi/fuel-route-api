"""Shared test fixtures: recorded OSRM responses, loaded stations and a clean slate per test."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from django.core.cache import cache
from django.core.management import call_command

from routing.selectors import get_station_table

FIXTURES = Path(__file__).parent / "fixtures"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving/"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"


def load_fixture(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return data


@pytest.fixture(autouse=True)
def clean_slate() -> Iterator[None]:
    """Every test starts with an empty cache and re-reads stations from its own database."""
    cache.clear()
    get_station_table.cache_clear()
    yield
    get_station_table.cache_clear()


@pytest.fixture
def stations(db: None) -> None:
    call_command("load_stations", stdout=open("/dev/null", "w"))  # noqa: SIM115


@pytest.fixture
def new_york_los_angeles() -> dict[str, Any]:
    return load_fixture("osrm_new_york_los_angeles.json")


@pytest.fixture
def chicago_indianapolis() -> dict[str, Any]:
    return load_fixture("osrm_chicago_indianapolis.json")


@pytest.fixture
def osrm() -> Iterator[respx.MockRouter]:
    """Replace OSRM (and Nominatim) with mocks. Unmocked calls fail the test."""
    with respx.mock(assert_all_called=False) as router:
        router.get(url__startswith=NOMINATIM_SEARCH_URL).mock(
            return_value=httpx.Response(200, json=[])
        )
        router.head("https://router.project-osrm.org/").mock(return_value=httpx.Response(400))
        yield router
