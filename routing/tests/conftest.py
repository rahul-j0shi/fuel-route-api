"""Shared test fixtures: recorded OSRM responses and a clean cache for every test."""

import json
from pathlib import Path
from typing import Any

import pytest
from django.core.cache import cache

FIXTURES = Path(__file__).parent / "fixtures"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving/"


def load_fixture(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return data


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    cache.clear()


@pytest.fixture
def new_york_los_angeles() -> dict[str, Any]:
    return load_fixture("osrm_new_york_los_angeles.json")


@pytest.fixture
def chicago_indianapolis() -> dict[str, Any]:
    return load_fixture("osrm_chicago_indianapolis.json")
