"""Domain errors and the handler that turns every error into RFC 9457 problem+json.

Code anywhere in the app raises one of these errors. Only this module knows how they
look over HTTP. The error classes are plain Python, so the engine can raise them
without loading Django.
"""

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from rest_framework.response import Response

logger = logging.getLogger(__name__)

PROBLEM_CONTENT_TYPE = "application/problem+json"
# Each error type links to its row in the README error table.
PROBLEM_TYPE_BASE = "https://github.com/rahul-j0shi/fuel-route-api#errors"


class FuelRouteError(Exception):
    """Base class for errors we expect and can explain to the caller."""

    status = 500
    slug = "internal-error"
    title = "Internal error"

    def __init__(self, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra


class InvalidQueryError(FuelRouteError):
    status, slug, title = 400, "invalid-query", "Invalid request"


class PlaceNotFoundError(FuelRouteError):
    status, slug, title = 422, "place-not-found", "Place not found"


class AmbiguousPlaceError(FuelRouteError):
    status, slug, title = 422, "ambiguous-place", "Place name is ambiguous"


class OutsideCoverageError(FuelRouteError):
    status, slug, title = 422, "outside-coverage", "Place is outside the service area"


class NoRouteError(FuelRouteError):
    status, slug, title = 422, "no-route", "No road route found"


class InfeasibleRouteError(FuelRouteError):
    status, slug, title = 422, "infeasible-route", "No fuel station within range"


class StationDataMissingError(FuelRouteError):
    status, slug, title = 503, "station-data-missing", "Station data is not loaded"


class RoutingRateLimitedError(FuelRouteError):
    status, slug, title = 503, "routing-rate-limited", "Routing service is busy"


class RoutingUpstreamError(FuelRouteError):
    status, slug, title = 502, "routing-upstream-error", "Routing service error"


class RoutingTimeoutError(FuelRouteError):
    status, slug, title = 504, "routing-timeout", "Routing service timed out"


def problem_details(error: FuelRouteError) -> dict[str, Any]:
    """Return the RFC 9457 body for a domain error."""
    return {
        "type": f"{PROBLEM_TYPE_BASE}-{error.slug}",
        "title": error.title,
        "status": error.status,
        "detail": error.detail,
        **error.extra,
    }


def problem_details_exception_handler(exc: Exception, context: dict[str, Any]) -> "Response":
    """Turn domain errors and DRF errors into problem+json responses (DRF hook)."""
    # Imported here, not at the top, so the error classes above stay free of Django.
    from rest_framework import exceptions as drf_exceptions
    from rest_framework.response import Response
    from rest_framework.views import exception_handler as drf_exception_handler

    if isinstance(exc, FuelRouteError):
        headers = {"Retry-After": "5"} if exc.status in (503, 504) else None
        return Response(
            problem_details(exc),
            status=exc.status,
            content_type=PROBLEM_CONTENT_TYPE,
            headers=headers,
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        # An error we did not expect. Log it in full, but tell the caller nothing internal.
        logger.exception("unhandled_error", exc_info=exc)
        body = {
            "type": f"{PROBLEM_TYPE_BASE}-internal-error",
            "title": "Internal error",
            "status": 500,
            "detail": "Something went wrong on our side. Please try again.",
        }
        return Response(body, status=500, content_type=PROBLEM_CONTENT_TYPE)

    if isinstance(exc, drf_exceptions.ValidationError):
        body = {
            "type": f"{PROBLEM_TYPE_BASE}-invalid-query",
            "title": "Invalid request",
            "status": response.status_code,
            "detail": "Some query parameters are missing or invalid.",
            "errors": response.data,
        }
    else:
        body = {
            "type": "about:blank",  # RFC 9457: a plain HTTP error with nothing to add
            "title": response.status_text,
            "status": response.status_code,
            "detail": str(getattr(exc, "detail", exc)),
        }
    response.data = body
    response.content_type = PROBLEM_CONTENT_TYPE
    return response
