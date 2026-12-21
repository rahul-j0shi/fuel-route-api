"""Nominatim (OpenStreetMap) geocoding client.

Used only when the offline place lookup misses, for example for a street address.
Each call is counted in `meta.geocoding_api_calls`.
"""

import httpx
from django.conf import settings

from routing.exceptions import RoutingTimeoutError, RoutingUpstreamError

USER_AGENT = "fuel-route-api/1.0 (+https://github.com/rahul-j0shi/fuel-route-api)"
_client = httpx.Client(
    headers={"User-Agent": USER_AGENT},
    timeout=httpx.Timeout(10.0, connect=3.0),
)


def geocode_address(query: str) -> tuple[float, float, str] | None:
    """Return (lat, lon, display name) for the best US match, or None if nothing matches.

    Raises:
        RoutingTimeoutError: Nominatim did not answer in time.
        RoutingUpstreamError: Nominatim answered with an error.
    """
    try:
        response = _client.get(
            f"{settings.NOMINATIM_BASE_URL}/search",
            params={"q": query, "countrycodes": "us", "format": "json", "limit": 1},
        )
        response.raise_for_status()
    except httpx.TimeoutException as error:
        raise RoutingTimeoutError(
            "The geocoding service did not answer in time. Try again."
        ) from error
    except httpx.HTTPError as error:
        raise RoutingUpstreamError(
            "The geocoding service failed. Try 'City, ST' instead."
        ) from error

    try:
        results = response.json()
        if not results:
            return None
        best = results[0]
        return float(best["lat"]), float(best["lon"]), str(best["display_name"])
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise RoutingUpstreamError(
            "The geocoding service sent a response we cannot read. Try 'City, ST' instead."
        ) from error
