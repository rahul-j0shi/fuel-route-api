"""The full HTTP API, with OSRM replaced by recorded real responses."""

from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from django.conf import settings
from django.test import Client

from routing.exceptions import FuelRouteError
from routing.tests.conftest import OSRM_ROUTE_URL
from stations.models import FuelStation

ROUTE_URL = "/api/v1/route"
PROBLEM_JSON = "application/problem+json"


def get_route(client: Client, start: str, finish: str) -> Any:
    return client.get(ROUTE_URL, {"start": start, "finish": finish})


def legs_miles(body: dict[str, Any]) -> list[float]:
    """Road miles of every leg, including detours, rebuilt from the response alone."""
    points = (
        [(0.0, 0.0)]
        + [(stop["route_mile"], stop["detour_miles"] / 2) for stop in body["fuel_stops"]]
        + [(body["route"]["distance_miles"], 0.0)]
    )
    return [(b[0] - a[0]) + a[1] + b[1] for a, b in zip(points, points[1:], strict=False)]


@pytest.fixture
def new_york_route(osrm: respx.MockRouter, new_york_los_angeles: dict[str, Any]) -> respx.Route:
    return osrm.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(200, json=new_york_los_angeles)
    )


def test_new_york_to_los_angeles_returns_a_complete_plan(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    response = get_route(client, "New York, NY", "Los Angeles, CA")
    body = response.json()

    assert response.status_code == 200
    assert list(body) == [
        "start",
        "finish",
        "route",
        "start_fill",
        "fuel_stops",
        "summary",
        "meta",
    ]
    assert body["route"]["distance_miles"] == pytest.approx(2794.2, abs=0.1)
    assert body["route"]["geometry"]["type"] == "LineString"
    assert len(body["route"]["geometry"]["coordinates"]) > 100
    assert "/map?start=New+York%2C+NY&finish=Los+Angeles%2C+CA" in body["route"]["map_url"]
    assert len(body["fuel_stops"]) >= 5


def test_totals_add_up_and_the_gallon_ledger_balances(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    body = get_route(client, "New York, NY", "Los Angeles, CA").json()
    summary = body["summary"]

    assert summary["total_cost_usd"] == pytest.approx(
        body["start_fill"]["cost_usd"] + sum(s["cost_usd"] for s in body["fuel_stops"])
    )
    # The truck starts and ends empty, so it buys exactly what it burns.
    assert summary["gallons_purchased"] == pytest.approx(summary["gallons_burned"], abs=0.001)
    for fill in [body["start_fill"], *body["fuel_stops"]]:
        # Half a cent of rounding on the cost, plus under 0.3 cents from the rounded gallons.
        assert fill["cost_usd"] == pytest.approx(
            fill["gallons_purchased"] * fill["price_per_gallon_usd"], abs=0.008
        )


def test_no_leg_is_longer_than_500_miles(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    body = get_route(client, "New York, NY", "Los Angeles, CA").json()

    assert max(legs_miles(body)) <= 500 + 0.2  # response values are rounded to 0.1 mi


def test_exactly_one_routing_call(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    body = get_route(client, "New York, NY", "Los Angeles, CA").json()

    assert new_york_route.call_count == 1
    assert body["meta"]["routing_api_calls"] == 1


def test_repeat_request_is_served_from_the_cache_with_no_outside_calls(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    first = get_route(client, "New York, NY", "Los Angeles, CA").json()
    second = get_route(client, "new york , ny", "Los Angeles, California").json()

    assert new_york_route.call_count == 1
    assert second["meta"]["cached"] is True
    assert second["meta"]["routing_api_calls"] == 0
    assert second["fuel_stops"] == first["fuel_stops"]


def test_response_reports_timings_for_every_stage(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    timings = get_route(client, "New York, NY", "Los Angeles, CA").json()["meta"]["timings_ms"]

    assert {"geocode", "routing", "decode", "corridor", "optimize", "total"} <= set(timings)
    assert all(value >= 0 for value in timings.values())


def test_short_trip_buys_its_fuel_at_the_start_and_pays_for_every_gallon(
    client: Client, stations: None, osrm: respx.MockRouter, chicago_indianapolis: dict[str, Any]
) -> None:
    osrm.get(url__startswith=OSRM_ROUTE_URL).mock(
        return_value=httpx.Response(200, json=chicago_indianapolis)
    )

    body = get_route(client, "Chicago, IL", "Indianapolis, IN").json()

    summary = body["summary"]
    assert body["fuel_stops"] == []
    assert body["start_fill"]["gallons_purchased"] == pytest.approx(summary["gallons_burned"])
    assert summary["total_cost_usd"] == body["start_fill"]["cost_usd"] > 0
    assert summary["gallons_purchased"] == pytest.approx(summary["gallons_burned"], abs=0.01)


def test_a_stretch_with_no_stations_returns_422_naming_the_gap(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    FuelStation.objects.filter(lon__lt=-100).delete()  # nothing west of the 100th meridian

    response = get_route(client, "New York, NY", "Los Angeles, CA")
    body = response.json()

    assert response.status_code == 422
    assert body["title"] == "No fuel station within range"
    assert body["gap_start_mile"] < body["gap_end_mile"]
    assert "price file lists no fuel station" in body["detail"]


@pytest.mark.parametrize(
    ("params", "status", "title"),
    [
        ({"start": "New York, NY"}, 400, "Invalid request"),
        ({"start": "", "finish": "Dallas, TX"}, 400, "Invalid request"),
        ({"start": "Dallas, TX", "finish": "dallas,tx"}, 400, "Invalid request"),
        ({"start": "Springfield", "finish": "Dallas, TX"}, 422, "Place name is ambiguous"),
        (
            {"start": "Toronto, ON", "finish": "Dallas, TX"},
            422,
            "Place is outside the service area",
        ),
        (
            {"start": "Anchorage, AK", "finish": "Dallas, TX"},
            422,
            "Place is outside the service area",
        ),
        ({"start": "Zzyzxqq, TX", "finish": "Dallas, TX"}, 422, "Place not found"),
    ],
)
def test_bad_requests_return_problem_json(
    client: Client,
    stations: None,
    osrm: respx.MockRouter,
    params: dict[str, str],
    status: int,
    title: str,
) -> None:
    response = client.get(ROUTE_URL, params)
    body = response.json()

    assert response.status_code == status
    assert response["Content-Type"] == PROBLEM_JSON
    assert body["title"] == title
    assert body["status"] == status
    assert body["detail"]
    assert body["type"].startswith("https://")


@pytest.mark.parametrize(
    ("upstream", "status"),
    [
        (httpx.Response(429), 503),
        (httpx.ReadTimeout("slow"), 504),
        (httpx.Response(500, text="boom"), 502),
        (httpx.Response(400, json={"code": "NoRoute"}), 422),
    ],
)
def test_routing_failures_map_to_clear_statuses(
    client: Client,
    stations: None,
    osrm: respx.MockRouter,
    upstream: httpx.Response | Exception,
    status: int,
) -> None:
    route = osrm.get(url__startswith=OSRM_ROUTE_URL)
    route.mock(side_effect=upstream) if isinstance(upstream, Exception) else route.mock(
        return_value=upstream
    )

    response = get_route(client, "New York, NY", "Los Angeles, CA")

    assert response.status_code == status
    assert response["Content-Type"] == PROBLEM_JSON
    if status in (503, 504):
        assert response["Retry-After"]


def test_every_error_type_links_to_a_row_in_the_readme() -> None:
    readme = (Path(settings.BASE_DIR) / "README.md").read_text()
    slugs = {error.slug for error in [FuelRouteError, *FuelRouteError.__subclasses__()]}

    assert {slug for slug in slugs if f'<a id="errors-{slug}"></a>' not in readme} == set()


def test_wrong_method_is_a_plain_http_error(client: Client) -> None:
    response = client.post(ROUTE_URL)

    assert response.status_code == 405
    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json()["type"] == "about:blank"


@pytest.mark.parametrize("path", ["/api/v1/route", "/api/v1/route/", "/map", "/map/"])
def test_urls_work_with_and_without_a_slash_at_the_end(
    client: Client, stations: None, path: str
) -> None:
    # 400 for the missing places, not 404 for the URL.
    assert client.get(path).status_code == 400


def test_missing_station_data_returns_503_with_the_fix(client: Client, db: None) -> None:
    response = get_route(client, "New York, NY", "Los Angeles, CA")

    assert response.status_code == 503
    assert "load_stations" in response.json()["detail"]


def test_map_page_draws_the_route(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    response = client.get("/map", {"start": "New York, NY", "finish": "Los Angeles, CA"})

    assert response.status_code == 200
    assert b'id="plan-data"' in response.content
    assert b"leaflet" in response.content


def test_map_page_shows_errors_in_plain_words(client: Client, stations: None) -> None:
    response = client.get("/map", {"start": "Toronto, ON", "finish": "Dallas, TX"})

    assert response.status_code == 422
    assert b"not in the USA" in response.content


def test_openapi_schema_and_swagger_docs_load(client: Client) -> None:
    assert client.get("/api/schema/").status_code == 200
    assert client.get("/api/docs/").status_code == 200


def test_map_page_uses_keyless_esri_tiles_and_says_where_stations_are_shown(
    client: Client, stations: None, new_york_route: respx.Route
) -> None:
    response = client.get("/map", {"start": "New York, NY", "finish": "Los Angeles, CA"})

    assert b"arcgisonline.com" in response.content
    assert b"city's centre" in response.content
