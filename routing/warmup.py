"""Load everything a request needs when the server starts, so no request pays for it.

Without this, the first request after a restart is about 1 s slower: it imports every
view and serializer (~200 ms), reads the place list (~200 ms) and the stations (~50 ms),
and opens the connections to OSRM (~600 ms) and the cache.
"""

import logging
import time

from django.core.cache import cache
from django.db import DatabaseError
from django.urls import get_resolver

from routing.clients import osrm
from routing.exceptions import StationDataMissingError
from routing.geocoding import load_place_data
from routing.selectors import get_station_table

logger = logging.getLogger(__name__)


def warm_up() -> None:
    """Import the URL routes, load place and station data, and connect to OSRM and the cache."""
    started_s = time.perf_counter()
    get_resolver().url_patterns  # noqa: B018  # importing the URL list imports every view
    load_place_data()
    try:
        get_station_table()
    except (StationDataMissingError, DatabaseError):
        # Not fatal: the database may not be migrated or loaded yet. Requests will
        # explain how to fix it (503 with the command to run).
        logger.warning("warm_up stations_loaded=false")
    osrm.warm_connection()
    cache.get("warm-up")  # opens this process's cache connection (Redis in Docker)
    logger.info("warm_up ms=%.0f", (time.perf_counter() - started_s) * 1000)
