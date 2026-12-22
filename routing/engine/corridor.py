"""Find fuel stations near a route.

Each station near the route gets a route mile (how far along the route its nearest point
is) and a detour (extra road miles to reach it and come back). Pure Python, no Django.
"""

import numpy as np
from scipy.spatial import cKDTree

from routing.constants import CORRIDOR_MILES, DETOUR_ROAD_FACTOR, ROUTE_SAMPLE_SPACING_MILES
from routing.engine.geo import (
    chord_to_miles,
    haversine_miles,
    miles_to_chord,
    resample_route,
    to_unit_vectors,
)
from routing.engine.types import CorridorStation, Place, Route, StationTable

MILES_PER_DEGREE_LAT = 69.0


def find_corridor_stations(
    route: Route,
    table: StationTable,
    *,
    corridor_miles: float = CORRIDOR_MILES,
    detour_road_factor: float = DETOUR_ROAD_FACTOR,
    spacing_miles: float = ROUTE_SAMPLE_SPACING_MILES,
) -> list[CorridorStation]:
    """Return every station within `corridor_miles` of the route, in route order.

    The route is resampled every `spacing_miles`, so a route mile is accurate to half that.
    A station's detour is 2 x its straight-line distance to the route x `detour_road_factor`.
    """
    samples, sample_miles = resample_route(route.points, route.distance_miles, spacing_miles)

    # A cheap box test first, so the tree only sees stations that could be close.
    lat_margin = corridor_miles / MILES_PER_DEGREE_LAT
    lon_margin = lat_margin / max(np.cos(np.radians(np.abs(samples[:, 0]).max())), 0.1)
    in_box = np.flatnonzero(
        (table.lat >= samples[:, 0].min() - lat_margin)
        & (table.lat <= samples[:, 0].max() + lat_margin)
        & (table.lon >= samples[:, 1].min() - lon_margin)
        & (table.lon <= samples[:, 1].max() + lon_margin)
    )
    if in_box.size == 0:
        return []

    tree = cKDTree(to_unit_vectors(samples[:, 0], samples[:, 1]))
    chords, nearest = tree.query(
        to_unit_vectors(table.lat[in_box], table.lon[in_box]),
        distance_upper_bound=miles_to_chord(corridor_miles),
    )
    found = nearest < len(samples)  # the tree marks "nothing within the bound" with len(samples)
    offsets_miles = chord_to_miles(chords[found])

    corridor = [
        CorridorStation(
            station=table.stations[station_index],
            route_mile=float(sample_miles[sample_index]),
            detour_miles=float(2 * offset_miles * detour_road_factor),
        )
        for station_index, sample_index, offset_miles in zip(
            in_box[found], nearest[found], offsets_miles, strict=True
        )
    ]
    corridor.sort(key=lambda s: (s.route_mile, s.station.price_per_gallon_usd))
    return corridor


def find_start_fill(table: StationTable, start: Place) -> CorridorStation:
    """Return where the truck's first fuel is priced, as a stop at route mile 0.

    The truck starts with an empty tank and buys its first fuel at the start. The price file
    lists truck stops, not every station, so that fuel is priced at the nearest listed
    station (the cheapest one, if several share that spot). The stop has no detour.
    """
    miles = haversine_miles(
        np.full(table.lat.shape, start.lat),
        np.full(table.lon.shape, start.lon),
        table.lat,
        table.lon,
    )
    nearest = np.flatnonzero(miles == miles.min())
    station = min(
        (table.stations[i] for i in nearest),
        key=lambda s: (s.price_per_gallon_usd, s.opis_id),
    )
    return CorridorStation(station, route_mile=0.0, detour_miles=0.0)
