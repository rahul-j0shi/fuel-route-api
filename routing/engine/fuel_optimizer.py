"""Plan the cheapest fuel stops along a fixed route (the "gas station problem").

The truck drives a known route of `route_miles`. Each candidate station sits at a route mile
and needs a detour to reach. A stop at a station costs its detour in extra driving, which
uses fuel and range. Legs between consecutive stops are therefore:

    origin -> j    m_j + d_j
    i -> j         (m_j - m_i) + d_i + d_j
    i -> finish    (route_miles - m_i) + d_i

where m is the route mile and d is the one-way detour (half of `detour_miles`).

Key fact (Khuller, Malekian and Mestre, "To Fill or Not to Fill: The Gas Station Problem",
2007): some cheapest plan buys fuel at each stop in one of two ways only. Either it fills the
tank, or it buys just enough to reach the next stop. So the fuel left on arrival at a stop is
always 0 or (tank - leg from an earlier stop). That gives a small set of states per station,
and a dynamic program over them finds the true minimum.

Stops happen in route order. Stations at the same route mile are visited cheapest first.
Ties in cost are broken by fewer stops, then by less detour.
"""

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

from routing.constants import MAX_RANGE_MILES, MILES_PER_GALLON, START_FUEL_GALLONS
from routing.engine.types import CorridorStation, FuelPlan, FuelStop
from routing.exceptions import InfeasibleRouteError

EPS_GALLONS = 1e-9
EPS_USD = 1e-9  # costs closer than this are equal, so float noise never decides a tie


@dataclass(frozen=True, slots=True)
class _Node:
    """The origin, a candidate station, or the finish, in route order."""

    route_mile: float
    one_way_detour_miles: float
    price_per_gallon_usd: float  # infinite where fuel cannot be bought
    station: CorridorStation | None


@dataclass(frozen=True, slots=True)
class _State:
    """The cheapest known way to arrive at a node with a given amount of fuel."""

    cost_usd: float
    stops: int
    detour_miles: float
    fuel_on_arrival_gallons: float
    previous_node: int  # -1 for the starting state
    previous_fuel_key: float
    gallons_bought_at_previous: float

    def beats(self, other: "_State") -> bool:
        return _is_better(self.cost_usd, self.stops, self.detour_miles, other)


def _is_better(cost_usd: float, stops: int, detour_miles: float, other: "_State") -> bool:
    """Order plans by cost, then fewer stops, then less detour. Costs within EPS_USD tie."""
    if cost_usd < other.cost_usd - EPS_USD:
        return True
    if cost_usd > other.cost_usd + EPS_USD:
        return False
    return (stops, detour_miles) < (other.stops, other.detour_miles)


def optimize_fuel_stops(
    stations: Sequence[CorridorStation],
    route_miles: float,
    *,
    max_range_miles: float = MAX_RANGE_MILES,
    miles_per_gallon: float = MILES_PER_GALLON,
    start_fuel_gallons: float = START_FUEL_GALLONS,
) -> FuelPlan:
    """Return the cheapest set of fuel stops for the route.

    Runs in O(n * k log k) time, where n is the number of stations and k the number of
    stations within one tank of each other.

    Raises:
        InfeasibleRouteError: If some stretch of the route has no station within range.
    """
    tank_gallons = max_range_miles / miles_per_gallon
    nodes = _build_nodes(stations, route_miles)
    finish = len(nodes) - 1

    # Plain lists: this loop runs O(n * k) times, and list lookups beat attribute access.
    miles = [node.route_mile for node in nodes]
    half_detours = [node.one_way_detour_miles for node in nodes]

    def leg_gallons(i: int, j: int) -> float:
        return (miles[j] - miles[i] + half_detours[i] + half_detours[j]) / miles_per_gallon

    # Fuel levels are dictionary keys. Two paths that arrive with the same fuel share a key;
    # near-equal floats just add a state, which _useful_states later drops.
    states: list[dict[float, _State]] = [{} for _ in nodes]
    start = min(start_fuel_gallons, tank_gallons)
    states[0][start] = _State(0.0, 0, 0.0, start, -1, 0.0, 0.0)

    def relax(
        j: int,
        fuel: float,
        cost: float,
        stops: int,
        detour: float,
        i: int,
        key: float,
        bought: float,
    ) -> None:
        # Compare first, build the state only when it wins: this runs O(n * k) times.
        fuel = max(fuel, 0.0)
        current = states[j].get(fuel)
        if current is None or _is_better(cost, stops, detour, current):
            states[j][fuel] = _State(cost, stops, detour, fuel, i, key, bought)

    # The origin has no pump: the truck drives on its starting fuel to the first stop.
    for j in range(1, finish + 1):
        if miles[j] > start * miles_per_gallon + EPS_GALLONS:
            break  # nodes are in route order, so every later node is out of range too
        need = leg_gallons(0, j)
        if need <= start + EPS_GALLONS:  # a long detour can put a near station out of reach
            relax(j, start - need, 0.0, 0, 0.0, 0, start, 0.0)

    for i in range(1, finish):
        if not states[i]:
            continue
        node = nodes[i]
        price = node.price_per_gallon_usd
        stop_detour_miles = 2 * node.one_way_detour_miles
        ordered = _useful_states(states[i])

        # Buying x gallons from state s costs s.cost + x * price. With x = need - fuel (just
        # enough) or x = tank - fuel (fill up), the best state is the one with the smallest
        # s.cost - s.fuel * price. Prefix minima over states sorted by fuel find it fast.
        fuels = [state.fuel_on_arrival_gallons for _, state in ordered]
        best_so_far: list[tuple[float, int, float, float]] = []
        for key, state in ordered:
            adjusted = state.cost_usd - state.fuel_on_arrival_gallons * price
            entry = (adjusted, state.stops, state.detour_miles, key)
            if best_so_far:
                best_adjusted, best_stops, best_detour, _ = best_so_far[-1]
                if not (
                    adjusted < best_adjusted - EPS_USD
                    or (
                        adjusted <= best_adjusted + EPS_USD
                        and (state.stops, state.detour_miles) < (best_stops, best_detour)
                    )
                ):
                    entry = best_so_far[-1]
            best_so_far.append(entry)
        fill_adjusted, fill_stops, fill_detour, fill_key = best_so_far[-1]
        fill_bought = tank_gallons - states[i][fill_key].fuel_on_arrival_gallons
        fill_cost = fill_adjusted + tank_gallons * price

        for j in range(i + 1, finish + 1):
            if miles[j] - miles[i] > max_range_miles + EPS_GALLONS:
                break  # nodes are in route order, so every later node is out of range too
            need = leg_gallons(i, j)
            if need > tank_gallons + EPS_GALLONS:
                continue

            # Option 1: buy just enough to reach j. Only states with less fuel than the leg
            # needs are useful; with more, skipping this stop is never worse.
            below = bisect.bisect_left(fuels, need - EPS_GALLONS)
            if below:
                adjusted, stops, detour, key = best_so_far[below - 1]
                relax(
                    j,
                    0.0,
                    adjusted + need * price,
                    stops + 1,
                    detour + stop_detour_miles,
                    i,
                    key,
                    need - states[i][key].fuel_on_arrival_gallons,
                )

            # Option 2: fill the tank, then drive to j. Never useful right before the finish.
            if j != finish and fill_bought > EPS_GALLONS:
                relax(
                    j,
                    tank_gallons - need,
                    fill_cost,
                    fill_stops + 1,
                    fill_detour + stop_detour_miles,
                    i,
                    fill_key,
                    fill_bought,
                )

    if not states[finish]:
        raise _infeasible_route_error(nodes, states, max_range_miles)
    best_key = next(iter(states[finish]))
    for key, state in states[finish].items():
        if state.beats(states[finish][best_key]):
            best_key = key
    return _build_plan(nodes, states, best_key, start, route_miles, miles_per_gallon)


def greedy_fuel_stops(
    stations: Sequence[CorridorStation],
    route_miles: float,
    *,
    max_range_miles: float = MAX_RANGE_MILES,
    miles_per_gallon: float = MILES_PER_GALLON,
    start_fuel_gallons: float = START_FUEL_GALLONS,
) -> float:
    """Return the cost of the classic greedy plan. Exact only when every detour is 0.

    Used by the tests as an independent check. The rule: if a cheaper station is within
    reach, buy just enough to get there; otherwise fill up and go to the cheapest station
    within reach.
    """
    tank_gallons = max_range_miles / miles_per_gallon
    nodes = _build_nodes(stations, route_miles)
    finish = len(nodes) - 1
    miles = [node.route_mile for node in nodes]
    fuel = min(start_fuel_gallons, tank_gallons)
    cost = 0.0
    i = 0

    while i < finish:
        node = nodes[i]
        can_buy = i != 0
        reach_mile = node.route_mile + (tank_gallons if can_buy else fuel) * miles_per_gallon
        last = bisect.bisect_right(miles, reach_mile + EPS_GALLONS) - 1
        if last <= i:
            raise _infeasible_route_error(nodes, None, max_range_miles, reached=i)
        if last == finish and not can_buy and fuel * miles_per_gallon >= route_miles - EPS_GALLONS:
            return cost

        reachable = range(i + 1, last + 1)
        cheaper = (
            next(
                (j for j in reachable if nodes[j].price_per_gallon_usd < node.price_per_gallon_usd),
                None,
            )
            if can_buy
            else None
        )
        if cheaper is not None:
            target = cheaper
            buy = max(0.0, (miles[target] - miles[i]) / miles_per_gallon - fuel)
        elif last == finish:
            target = finish
            buy = max(0.0, (miles[finish] - miles[i]) / miles_per_gallon - fuel) if can_buy else 0.0
        else:
            target = min(
                (j for j in reachable if j != finish),
                key=lambda j: (nodes[j].price_per_gallon_usd, -j),
            )
            buy = tank_gallons - fuel if can_buy else 0.0

        cost += buy * node.price_per_gallon_usd if can_buy else 0.0
        fuel = fuel + buy - (miles[target] - miles[i]) / miles_per_gallon
        i = target
    return cost


def _build_nodes(stations: Sequence[CorridorStation], route_miles: float) -> list[_Node]:
    """Return origin, stations in visiting order, finish.

    Stations at the same route mile with the same detour are interchangeable, so only the
    cheapest is kept. This loses nothing and often shrinks the list a lot, because many
    stations share a city centre.
    """
    cheapest_at_point: dict[tuple[float, float], CorridorStation] = {}
    for s in stations:
        if not 0.0 <= s.route_mile <= route_miles:
            continue
        point = (s.route_mile, s.detour_miles)
        kept = cheapest_at_point.get(point)
        if kept is None or (s.station.price_per_gallon_usd, s.station.opis_id) < (
            kept.station.price_per_gallon_usd,
            kept.station.opis_id,
        ):
            cheapest_at_point[point] = s
    candidates = sorted(
        cheapest_at_point.values(),
        key=lambda s: (s.route_mile, s.station.price_per_gallon_usd, s.station.opis_id),
    )
    return [
        _Node(0.0, 0.0, math.inf, None),
        *(
            _Node(s.route_mile, s.detour_miles / 2, s.station.price_per_gallon_usd, s)
            for s in candidates
        ),
        _Node(route_miles, 0.0, math.inf, None),
    ]


def _useful_states(node_states: dict[float, _State]) -> list[tuple[float, _State]]:
    """Drop states that another state beats with at least as much fuel at no more cost.

    More fuel at the same place for the same money is never worse, so those states can
    never lead to a cheaper plan. Returns the rest sorted by fuel, lowest first.
    """
    useful: list[tuple[float, _State]] = []
    best: _State | None = None
    for key, state in sorted(node_states.items(), key=lambda item: -item[0]):
        if best is None or state.beats(best):
            useful.append((key, state))
            best = state
    useful.reverse()
    return useful


def _build_plan(
    nodes: list[_Node],
    states: list[dict[float, _State]],
    final_key: float,
    start_fuel_gallons: float,
    route_miles: float,
    miles_per_gallon: float,
) -> FuelPlan:
    """Walk back from the finish to list the stops, then total them up."""
    stops: list[FuelStop] = []
    visited_nodes = [len(nodes) - 1]
    j, key = len(nodes) - 1, final_key
    while (state := states[j][key]).previous_node > 0:
        i = state.previous_node
        arrival = states[i][state.previous_fuel_key].fuel_on_arrival_gallons
        corridor_station = nodes[i].station
        assert corridor_station is not None
        bought = state.gallons_bought_at_previous
        stops.append(
            FuelStop(
                station=corridor_station,
                fuel_on_arrival_gallons=arrival,
                gallons_purchased=bought,
                cost_usd=bought * nodes[i].price_per_gallon_usd,
            )
        )
        visited_nodes.append(i)
        j, key = i, state.previous_fuel_key
    visited_nodes.append(0)
    stops.reverse()
    visited_nodes.reverse()

    final_state = states[len(nodes) - 1][final_key]
    legs_miles = [
        (nodes[b].route_mile - nodes[a].route_mile)
        + nodes[a].one_way_detour_miles
        + nodes[b].one_way_detour_miles
        for a, b in zip(visited_nodes, visited_nodes[1:], strict=False)
    ]
    detour_miles = sum(stop.station.detour_miles for stop in stops)
    return FuelPlan(
        stops=tuple(stops),
        total_cost_usd=sum(stop.cost_usd for stop in stops),
        gallons_start=start_fuel_gallons,
        gallons_purchased=sum(stop.gallons_purchased for stop in stops),
        gallons_burned=(route_miles + detour_miles) / miles_per_gallon,
        gallons_end=final_state.fuel_on_arrival_gallons,
        max_leg_miles=max(legs_miles),
    )


def _infeasible_route_error(
    nodes: list[_Node],
    states: list[dict[float, _State]] | None,
    max_range_miles: float,
    reached: int | None = None,
) -> InfeasibleRouteError:
    """Explain where the truck gets stuck: the last reachable point and the next station."""
    if reached is None:
        assert states is not None
        reached = max(i for i, node_states in enumerate(states) if node_states)
    gap_start_mile = nodes[reached].route_mile
    gap_end_mile = nodes[reached + 1].route_mile
    return InfeasibleRouteError(
        f"No fuel station within {max_range_miles:.0f} miles between mile "
        f"{gap_start_mile:.0f} and mile {gap_end_mile:.0f} of the route. Try a different route.",
        gap_start_mile=round(gap_start_mile, 1),
        gap_end_mile=round(gap_end_mile, 1),
    )
