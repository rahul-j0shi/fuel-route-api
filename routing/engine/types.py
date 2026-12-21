"""Value objects shared by the engine, the services and the API.

All are frozen: once built, they never change, so they are safe to cache and share
between threads. Every number carries its unit in its name.
"""

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class Place:
    """A resolved start or finish location."""

    name: str
    state: str
    lat: float
    lon: float

    @property
    def label(self) -> str:
        return f"{self.name}, {self.state}"


@dataclass(frozen=True, slots=True, eq=False)
class Route:
    """A driving route from the routing service.

    `points` is an (N, 2) array of (lat, lon). `distance_miles` is the road distance the
    routing service reports, which we treat as the true length of the route.
    """

    distance_miles: float
    duration_s: float
    points: FloatArray


@dataclass(frozen=True, slots=True)
class Station:
    """A truck stop from the price file."""

    opis_id: int
    name: str
    address: str
    city: str
    state: str
    lat: float
    lon: float
    price_per_gallon_usd: float


@dataclass(frozen=True, slots=True, eq=False)
class StationTable:
    """All stations in memory: a tuple for details, plus arrays for fast maths."""

    stations: tuple[Station, ...]
    lat: FloatArray
    lon: FloatArray
    dataset_version: str


@dataclass(frozen=True, slots=True)
class CorridorStation:
    """A station near the route.

    `route_mile` is how far along the route the station's exit is. `detour_miles` is the
    extra driving for a stop there: leave the route, reach the station, come back.
    """

    station: Station
    route_mile: float
    detour_miles: float


@dataclass(frozen=True, slots=True)
class FuelStop:
    """One stop in the plan and what the truck buys there."""

    station: CorridorStation
    fuel_on_arrival_gallons: float
    gallons_purchased: float
    cost_usd: float


@dataclass(frozen=True, slots=True)
class FuelPlan:
    """The cheapest plan for one route, with a gallon ledger that must balance:

    gallons_start + gallons_purchased - gallons_burned == gallons_end
    """

    stops: tuple[FuelStop, ...]
    total_cost_usd: float
    gallons_start: float
    gallons_purchased: float
    gallons_burned: float
    gallons_end: float
    max_leg_miles: float = field(default=0.0)
