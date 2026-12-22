"""Find fuel stations near a route.

Each station near the route gets a route mile (how far along the route its nearest point
is) and a detour (extra road miles to reach it and come back). Pure Python, no Django.

The truck starts with an empty tank, so `add_start_pump` picks where it fills up first.
"""

import numpy as np
from scipy.spatial import cKDTree

from routing.constants import (
    CORRIDOR_MILES,
    DETOUR_ROAD_FACTOR,
    ROUTE_SAMPLE_SPACING_MILES,
    START_PUMP_MILES,
)
from routing.engine.geo import chord_to_miles, miles_to_chord, resample_route, to_unit_vectors
from routing.engine.types import CorridorStation, Route, StationTable
from routing.exceptions import InfeasibleRouteError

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


def add_start_pump(
    corridor: list[CorridorStation], *, start_pump_miles: float = START_PUMP_MILES
) -> list[CorridorStation]:
    """Return the corridor with the truck's first fill-up added at route mile 0.

    The truck starts empty, so it fills up at the cheapest station within `start_pump_miles`
    road miles of the start. That station is treated as if it were at the start, with no
    detour: the short drive to it is the one bit of fuel the total does not count.

    Raises:
        InfeasibleRouteError: No station is close enough to the start.
    """
    nearby = [s for s in corridor if s.route_mile + s.detour_miles / 2 <= start_pump_miles]
    if not nearby:
        next_mile = corridor[0].route_mile if corridor else None
        raise InfeasibleRouteError(
            f"No fuel station within {start_pump_miles:.0f} miles of the start. The truck "
            "starts with an empty tank, so it must fill up near the start. "
            "Try a start in or near a town.",
            gap_start_mile=0.0,
            gap_end_mile=None if next_mile is None else round(next_mile, 1),
        )
    cheapest = min(nearby, key=lambda s: (s.station.price_per_gallon_usd, s.station.opis_id))
    return [CorridorStation(cheapest.station, route_mile=0.0, detour_miles=0.0), *corridor]
