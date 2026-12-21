"""OSRM routing client: the only routing call the API makes, once per new route.

Uses the free public OSRM server by default (no key). Set `OSRM_BASE_URL` to use your own.
"""

import contextlib

import httpx
from django.conf import settings

from routing.constants import METERS_PER_MILE
from routing.engine.geo import decode_polyline
from routing.engine.types import Place, Route
from routing.exceptions import (
    NoRouteError,
    RoutingRateLimitedError,
    RoutingTimeoutError,
    RoutingUpstreamError,
)

USER_AGENT = "fuel-route-api/1.0 (+https://github.com/rahul-j0shi/fuel-route-api)"
NO_ROUTE_CODES = {"NoRoute", "NoSegment"}

# One client per process keeps the TLS connection open between requests. A reused
# connection cut a coast-to-coast call from about 1.7 s to about 0.6 s in our tests.
_client = httpx.Client(
    headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"},
    # The slowest real coast-to-coast answer we measured took 1.8 s. 5 s leaves room and caps
    # the worst case when OSRM hangs.
    timeout=httpx.Timeout(5.0, connect=3.0),
)


def fetch_route(start: Place, finish: Place) -> Route:
    """Return the driving route between two places.

    Raises:
        NoRouteError: OSRM found no road route between the places.
        RoutingRateLimitedError: OSRM asked us to slow down (HTTP 429).
        RoutingTimeoutError: OSRM did not answer in time.
        RoutingUpstreamError: OSRM failed or sent a response we cannot read.
    """
    url = (
        f"{settings.OSRM_BASE_URL}/route/v1/driving/"
        f"{start.lon},{start.lat};{finish.lon},{finish.lat}"
    )
    try:
        response = _client.get(url, params={"overview": "full", "geometries": "polyline"})
    except httpx.TimeoutException as error:
        raise RoutingTimeoutError(
            "The routing service did not answer in time. Try again."
        ) from error
    except httpx.HTTPError as error:
        raise RoutingUpstreamError("Could not reach the routing service. Try again.") from error

    if response.status_code == 429:
        raise RoutingRateLimitedError("The routing service is busy. Try again in a few seconds.")
    try:
        body = response.json()
    except ValueError as error:
        raise RoutingUpstreamError("The routing service sent a response we cannot read.") from error

    code = body.get("code") if isinstance(body, dict) else None
    if code in NO_ROUTE_CODES:
        raise NoRouteError(f"No road route found between {start.label} and {finish.label}.")
    if response.status_code != 200 or code != "Ok":
        raise RoutingUpstreamError(f"The routing service failed (HTTP {response.status_code}).")
    return _parse_route(body)


def _parse_route(body: dict[str, object]) -> Route:
    try:
        best = body["routes"][0]  # type: ignore[index]
        points = decode_polyline(best["geometry"])
        distance_miles = float(best["distance"]) / METERS_PER_MILE
    except (KeyError, IndexError, TypeError, ValueError, UnicodeEncodeError) as error:
        raise RoutingUpstreamError("The routing service sent a response we cannot read.") from error
    if points.ndim != 2 or len(points) < 2 or distance_miles <= 0:
        raise RoutingUpstreamError("The routing service sent an empty route.")
    return Route(distance_miles=distance_miles, points=points)


def warm_connection() -> None:
    """Open the pooled connection to OSRM at startup (TCP + TLS, about 0.6 s).

    Sends a HEAD request, not a routing call, so the first real route skips the handshake.
    Any error is ignored: the first request will simply connect itself.
    """
    with contextlib.suppress(httpx.HTTPError):
        _client.head(f"{settings.OSRM_BASE_URL}/", timeout=3.0)
