"""The classic greedy answer to the gas station problem, used to check the optimizer.

It shares no code with the optimizer, so a mistake in one does not hide in the other.
"""

from collections.abc import Sequence

from routing.constants import MAX_RANGE_MILES, MILES_PER_GALLON, START_FUEL_GALLONS
from routing.engine.types import CorridorStation
from routing.exceptions import InfeasibleRouteError

EPS_GALLONS = 1e-9


def greedy_fuel_stops(
    stations: Sequence[CorridorStation],
    route_miles: float,
    *,
    max_range_miles: float = MAX_RANGE_MILES,
    miles_per_gallon: float = MILES_PER_GALLON,
    start_fuel_gallons: float = START_FUEL_GALLONS,
) -> float:
    """Return the cost of the cheapest plan. Exact only when every detour is 0.

    The rule: if a cheaper station (or the finish) is within reach, buy just enough to get
    there. Otherwise fill up and drive to the cheapest station within reach.
    """
    tank_gallons = max_range_miles / miles_per_gallon
    pumps = sorted(
        (s.route_mile, s.station.price_per_gallon_usd)
        for s in stations
        if 0.0 <= s.route_mile <= route_miles
    )
    # The finish counts as a free pump, so the greedy never buys more than it needs to arrive.
    pumps.append((route_miles, 0.0))

    # The origin has no pump: drive on the starting fuel to the cheapest pump it can reach.
    mile, price = 0.0, float("inf")
    fuel_gallons = min(start_fuel_gallons, tank_gallons)
    cost_usd = 0.0
    index = -1
    while index < len(pumps) - 1:
        can_buy = index >= 0
        reach_gallons = tank_gallons if can_buy else fuel_gallons
        reachable = [
            i
            for i in range(index + 1, len(pumps))
            if (pumps[i][0] - mile) / miles_per_gallon <= reach_gallons + EPS_GALLONS
        ]
        if not reachable:
            raise InfeasibleRouteError("The greedy found no pump within reach.")
        cheaper = [i for i in reachable if pumps[i][1] < price] if can_buy else []
        target = cheaper[0] if cheaper else min(reachable, key=lambda i: (pumps[i][1], -i))
        need_gallons = (pumps[target][0] - mile) / miles_per_gallon
        if can_buy:
            wanted_gallons = need_gallons if cheaper else tank_gallons
            bought_gallons = max(0.0, wanted_gallons - fuel_gallons)
            cost_usd += bought_gallons * price
            fuel_gallons += bought_gallons
        fuel_gallons -= need_gallons
        mile, price = pumps[target]
        index = target
    return cost_usd
