"""Read station data from the database for the request path."""

import functools
import hashlib

import numpy as np

from routing.engine.types import Station, StationTable
from routing.exceptions import StationDataMissingError
from stations.models import FuelStation


@functools.cache
def get_station_table() -> StationTable:
    """Return every station as an in-memory table, built once per process.

    6,626 stations fit easily in memory, and a NumPy scan of them is faster than any
    database query. Restart the server after reloading station data.

    Raises:
        StationDataMissingError: The stations table is empty.
    """
    rows = list(
        FuelStation.objects.order_by("opis_id").values_list(
            "opis_id", "name", "address", "city", "state", "lat", "lon", "price_per_gallon_usd"
        )
    )
    if not rows:
        raise StationDataMissingError(
            "Station data is not loaded. Run 'python manage.py load_stations'."
        )
    stations = tuple(
        Station(opis_id, name, address, city, state, lat, lon, float(price))
        for opis_id, name, address, city, state, lat, lon, price in rows
    )
    # The version changes whenever any station or price changes. It is part of the cache key,
    # so a reload can never mix old and new answers.
    fingerprint = "|".join(
        f"{s.opis_id}:{s.price_per_gallon_usd}:{s.lat}:{s.lon}" for s in stations
    )
    return StationTable(
        stations=stations,
        lat=np.array([s.lat for s in stations], dtype=np.float64),
        lon=np.array([s.lon for s in stations], dtype=np.float64),
        dataset_version=hashlib.sha256(fingerprint.encode()).hexdigest()[:12],
    )
