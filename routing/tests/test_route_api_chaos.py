"""Chaos tests: garbage input and a failing outside world. The API must never crash.

Every response must be either a 200 plan or a clear problem+json error with a 4xx/5xx status
that we chose on purpose. A 500 means we missed a case.
"""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
import respx
from django.test import Client
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from routing.selectors import get_station_table
from routing.tests.conftest import NOMINATIM_SEARCH_URL, OSRM_ROUTE_URL

ROUTE_URL = "/api/v1/route"
EXPECTED_STATUSES = {200, 400, 422, 502, 503, 504}
NASTY_STRINGS = [
    "' OR 1=1 --",
    "<script>alert(1)</script>",
    "../../etc/passwd",
    "%00%ff",
    "\x00\x1f\x7f",
    "🚚⛽️, TX",
    ",",
    ", , ,",
    "NaN,NaN",
    "inf,-inf",
    "1e309,1e309",
    "90,180",
    "-90,-180",
    "Dallas, TX, USA, Earth",
    "Dallas;TX",
    "Dallas\nTX",
    "D" * 200,
    "Springfield, ZZ",
    "   ",
]


def assert_well_formed(response: Any) -> None:
    assert response.status_code in EXPECTED_STATUSES, response.content[:300]
    if response.status_code != 200:
        assert response["Content-Type"] == "application/problem+json"
        body = response.json()
        assert {"type", "title", "status", "detail"} <= set(body)


@pytest.fixture
def working_osrm(osrm: respx.MockRouter, chicago_indianapolis: dict[str, Any]) -> respx.MockRouter:
    osrm.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(200, json=chicago_indianapolis)
    )
    return osrm


@pytest.mark.parametrize("nasty", NASTY_STRINGS)
def test_nasty_strings_never_crash_the_api(
    client: Client, stations: None, working_osrm: respx.MockRouter, nasty: str
) -> None:
    assert_well_formed(client.get(ROUTE_URL, {"start": nasty, "finish": "Dallas, TX"}))
    assert_well_formed(client.get(ROUTE_URL, {"start": "Dallas, TX", "finish": nasty}))


@settings(
    max_examples=150, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(start=st.text(max_size=250), finish=st.text(max_size=250))
def test_random_text_never_crashes_the_api(
    client: Client, stations: None, working_osrm: respx.MockRouter, start: str, finish: str
) -> None:
    assert_well_formed(client.get(ROUTE_URL, {"start": start, "finish": finish}))


@settings(
    max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    lat=st.floats(min_value=-90, max_value=90, allow_nan=False),
    lon=st.floats(min_value=-180, max_value=180, allow_nan=False),
)
def test_random_coordinates_never_crash_the_api(
    client: Client, stations: None, working_osrm: respx.MockRouter, lat: float, lon: float
) -> None:
    assert_well_formed(client.get(ROUTE_URL, {"start": f"{lat},{lon}", "finish": "Dallas, TX"}))


@pytest.mark.parametrize(
    "query_string",
    [
        "",
        "start=&finish=",
        "start=Dallas,TX",
        "finish=Dallas,TX",
        "start=Dallas,TX&start=Austin,TX&finish=Houston,TX",
        "start=Dallas,TX&finish=Houston,TX&debug=1&format=xml",
        "start=%ZZ&finish=%",
    ],
)
def test_odd_query_strings_never_crash_the_api(
    client: Client, stations: None, working_osrm: respx.MockRouter, query_string: str
) -> None:
    assert_well_formed(client.get(f"{ROUTE_URL}?{query_string}"))


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("connection refused"),
        httpx.ConnectTimeout("connect timeout"),
        httpx.ReadTimeout("read timeout"),
        httpx.RemoteProtocolError("connection dropped mid-response"),
        httpx.Response(200, content=b'{"code": "Ok", "routes": [{"geometry": "_p~iF~ps|U'),
        httpx.Response(200, content=b"\x89PNG\r\n\x1a\n binary junk"),
        httpx.Response(200, json={"code": "Ok", "routes": [{"distance": -5}]}),
        httpx.Response(200, json={"code": "Ok"}),
        httpx.Response(200, json=None),
        httpx.Response(301, headers={"Location": "https://elsewhere.example"}),
        httpx.Response(403, text="Forbidden"),
        httpx.Response(429, headers={"Retry-After": "60"}),
        httpx.Response(500),
        httpx.Response(503, text="<html>Service Unavailable</html>"),
    ],
)
def test_any_osrm_failure_becomes_a_clear_error(
    client: Client, stations: None, osrm: respx.MockRouter, failure: Any
) -> None:
    route = osrm.get(url__startswith=OSRM_ROUTE_URL)
    if isinstance(failure, Exception):
        route.mock(side_effect=failure)
    else:
        route.mock(return_value=failure)

    response = client.get(ROUTE_URL, {"start": "New York, NY", "finish": "Los Angeles, CA"})

    assert_well_formed(response)
    assert response.status_code in {502, 503, 504}


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("refused"),
        httpx.Response(500),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=[{"lat": "x", "lon": "y", "display_name": "broken"}]),
        httpx.Response(200, json=[{"unexpected": "shape"}]),
    ],
)
def test_any_nominatim_failure_becomes_a_clear_error(
    client: Client, stations: None, failure: Any
) -> None:
    with respx.mock(assert_all_called=False) as router:
        route = router.get(url__startswith=NOMINATIM_SEARCH_URL)
        if isinstance(failure, Exception):
            route.mock(side_effect=failure)
        else:
            route.mock(return_value=failure)

        response = client.get(
            ROUTE_URL, {"start": "1 Unknown Street, Dallas, TX", "finish": "Austin, TX"}
        )

    assert_well_formed(response)
    assert response.status_code in {422, 502, 504}


def test_many_parallel_identical_requests_share_one_routing_call(
    stations: None, osrm: respx.MockRouter, new_york_los_angeles: dict[str, Any]
) -> None:
    route = osrm.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(200, json=new_york_los_angeles)
    )
    get_station_table()  # load once here: worker threads have no access to the test database

    def call(_: int) -> tuple[int, float]:
        response = Client().get(ROUTE_URL, {"start": "New York, NY", "finish": "Los Angeles, CA"})
        return response.status_code, response.json()["summary"]["total_cost_usd"]

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(call, range(48)))

    assert {status for status, _ in results} == {200}
    assert len({total for _, total in results}) == 1
    # 48 identical requests at once still make one routing call: the rest wait for it.
    assert route.call_count == 1
