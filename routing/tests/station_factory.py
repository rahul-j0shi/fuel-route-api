"""Build small corridor stations for optimizer tests."""

import itertools

from routing.engine.types import CorridorStation, Station

_ids = itertools.count(1)


def corridor_station(route_mile: float, price: float, detour_miles: float = 0.0) -> CorridorStation:
    opis_id = next(_ids)
    station = Station(
        opis_id=opis_id,
        name=f"Station {opis_id}",
        address="I-80",
        city="Test",
        state="NE",
        lat=0.0,
        lon=0.0,
        price_per_gallon_usd=price,
    )
    return CorridorStation(station=station, route_mile=route_mile, detour_miles=detour_miles)
