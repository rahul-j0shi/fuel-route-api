from typing import Any

import httpx
import pytest
import respx

from routing.clients.osrm import decode_route, fetch_route
from routing.engine.types import Place
from routing.exceptions import (
    NoRouteError,
    RoutingRateLimitedError,
    RoutingTimeoutError,
    RoutingUpstreamError,
)
from routing.tests.conftest import OSRM_ROUTE_URL

CHICAGO = Place("Chicago", "IL", 41.85003, -87.65005)
INDIANAPOLIS = Place("Indianapolis", "IN", 39.76838, -86.15804)


@respx.mock
def test_requests_the_full_route_as_lon_lat_pairs(chicago_indianapolis: dict[str, Any]) -> None:
    call = respx.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(200, json=chicago_indianapolis)
    )

    fetch_route(CHICAGO, INDIANAPOLIS)

    request = call.calls.last.request
    assert request.url.path == "/route/v1/driving/-87.65005,41.85003;-86.15804,39.76838"
    assert request.url.params["overview"] == "full"
    assert request.url.params["geometries"] == "polyline"
    assert "fuel-route-api" in request.headers["User-Agent"]


@respx.mock
def test_converts_meters_to_miles_and_decodes_the_geometry(
    chicago_indianapolis: dict[str, Any],
) -> None:
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(200, json=chicago_indianapolis)
    )

    route = decode_route(fetch_route(CHICAGO, INDIANAPOLIS))

    assert route.distance_miles == pytest.approx(180.0, abs=0.1)
    assert route.points.shape[1] == 2
    assert route.points[0] == pytest.approx([41.85, -87.65], abs=0.01)
    assert route.points[-1] == pytest.approx([39.77, -86.16], abs=0.01)


@pytest.mark.parametrize("code", ["NoRoute", "NoSegment"])
@respx.mock
def test_no_road_route_raises_no_route_error(code: str) -> None:
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(400, json={"code": code, "message": "x"})
    )

    with pytest.raises(NoRouteError):
        fetch_route(CHICAGO, INDIANAPOLIS)


@respx.mock
def test_http_429_raises_rate_limited_error() -> None:
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=httpx.Response(429))

    with pytest.raises(RoutingRateLimitedError):
        fetch_route(CHICAGO, INDIANAPOLIS)


@respx.mock
def test_timeout_raises_timeout_error() -> None:
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(RoutingTimeoutError):
        fetch_route(CHICAGO, INDIANAPOLIS)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text="Internal Server Error"),
        httpx.Response(502, json={"code": "Error"}),
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"code": "Ok", "routes": []}),
        httpx.Response(200, json={"code": "Ok", "routes": [{"geometry": "??", "distance": 5}]}),
        httpx.Response(
            200, json={"code": "Ok", "routes": [{"geometry": "", "distance": 0, "duration": 0}]}
        ),
        httpx.Response(200, json=["not", "an", "object"]),
    ],
)
@respx.mock
def test_broken_upstream_responses_raise_upstream_error(response: httpx.Response) -> None:
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=response)

    with pytest.raises(RoutingUpstreamError):
        decode_route(fetch_route(CHICAGO, INDIANAPOLIS))


@respx.mock
def test_connection_failure_raises_upstream_error() -> None:
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(side_effect=httpx.ConnectError("refused"))

    with pytest.raises(RoutingUpstreamError):
        fetch_route(CHICAGO, INDIANAPOLIS)
