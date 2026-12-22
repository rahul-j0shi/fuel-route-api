"""HTTP API for route plans. Thin by design: validate, call the service, shape the output."""

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from urllib.parse import urlencode

from django.urls import reverse
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.engine.types import FuelStop, Place
from routing.services import RoutePlan, plan_route

CENTS = Decimal("0.01")
# Enough digits that gallons x price gives the shown cost, to the cent.
PRICE_DECIMALS = 5
GALLON_DECIMALS = 3


class PlaceOutputSerializer(serializers.Serializer):
    query = serializers.CharField()
    name = serializers.CharField()
    state = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()


class StationOutputSerializer(serializers.Serializer):
    opis_id = serializers.IntegerField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()


class FuelStopOutputSerializer(serializers.Serializer):
    sequence = serializers.IntegerField()
    station = StationOutputSerializer()
    route_mile = serializers.FloatField()
    detour_miles = serializers.FloatField()
    price_per_gallon_usd = serializers.FloatField()
    gallons_purchased = serializers.FloatField()
    cost_usd = serializers.FloatField()


class StartFillOutputSerializer(serializers.Serializer):
    price_from_station = StationOutputSerializer(
        help_text="The nearest listed station; its price is used for the fuel bought at the start"
    )
    price_from_station_miles = serializers.FloatField(help_text="Straight-line miles from start")
    price_per_gallon_usd = serializers.FloatField()
    gallons_purchased = serializers.FloatField()
    cost_usd = serializers.FloatField()


class RouteOutputSerializer(serializers.Serializer):
    distance_miles = serializers.FloatField()
    geometry = serializers.JSONField(help_text="GeoJSON LineString, simplified for display")
    map_url = serializers.URLField()


class SummaryOutputSerializer(serializers.Serializer):
    total_cost_usd = serializers.FloatField(
        help_text="Start fill plus every stop, in USD: all the fuel the trip burns"
    )
    number_of_stops = serializers.IntegerField()
    gallons_purchased = serializers.FloatField()
    gallons_burned = serializers.FloatField(help_text="Route miles plus detours, at 10 mpg")


class MetaOutputSerializer(serializers.Serializer):
    cached = serializers.BooleanField()
    routing_api_calls = serializers.IntegerField()
    timings_ms = serializers.DictField(child=serializers.FloatField())


class RoutePlanApi(APIView):
    """GET /api/v1/route: the route and the cheapest fuel stops between two US places."""

    class InputSerializer(serializers.Serializer):
        start = serializers.CharField(
            max_length=200, help_text="'City, ST', 'City, State', 'lat,lon' or a big US city"
        )
        finish = serializers.CharField(max_length=200, help_text="Same formats as start")

    class OutputSerializer(serializers.Serializer):
        start = PlaceOutputSerializer()
        finish = PlaceOutputSerializer()
        route = RouteOutputSerializer()
        start_fill = StartFillOutputSerializer()
        fuel_stops = FuelStopOutputSerializer(many=True)
        summary = SummaryOutputSerializer()
        meta = MetaOutputSerializer()

    @extend_schema(
        parameters=[InputSerializer],
        responses={
            200: OutputSerializer,
            400: OpenApiResponse(description="Missing or invalid input (problem+json)"),
            422: OpenApiResponse(
                description="Unknown, ambiguous or non-US place; no route; "
                "no station within range (problem+json)"
            ),
            502: OpenApiResponse(description="Routing service error (problem+json)"),
            503: OpenApiResponse(description="Station data not loaded, or routing busy"),
            504: OpenApiResponse(description="Routing service timeout (problem+json)"),
        },
        examples=[
            OpenApiExample(
                "Coast to coast", value={"start": "New York, NY", "finish": "Los Angeles, CA"}
            ),
        ],
    )
    def get(self, request: Request) -> Response:
        params = self.InputSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        plan = plan_route(params.validated_data["start"], params.validated_data["finish"])
        map_url = request.build_absolute_uri(
            reverse("route-map")
            + "?"
            + urlencode({"start": plan.start_query, "finish": plan.finish_query})
        )
        return Response(self.OutputSerializer(present_route_plan(plan, map_url)).data)


def present_route_plan(plan: RoutePlan, map_url: str) -> dict[str, Any]:
    """Shape a plan for output. All rounding happens here, and only here.

    The plan's first stop is the fuel bought at the start; the rest are stops on the way.
    `total_cost_usd` is the sum of the rounded costs, so the numbers always add up.
    """
    fuel = plan.fuel_plan
    costs = [_cents(stop.cost_usd) for stop in fuel.stops]
    start_fill, *stops = fuel.stops
    return {
        "start": _place(plan.start_query, plan.start),
        "finish": _place(plan.finish_query, plan.finish),
        "route": {
            "distance_miles": round(plan.distance_miles, 1),
            "geometry": {"type": "LineString", "coordinates": plan.geometry_lon_lat},
            "map_url": map_url,
        },
        "start_fill": {
            "price_from_station": _station(start_fill),
            "price_from_station_miles": round(plan.start_fill_source_miles, 1),
            "price_per_gallon_usd": round(
                start_fill.station.station.price_per_gallon_usd, PRICE_DECIMALS
            ),
            "gallons_purchased": round(start_fill.gallons_purchased, GALLON_DECIMALS),
            "cost_usd": float(costs[0]),
        },
        "fuel_stops": [
            {
                "sequence": index,
                "station": _station(stop),
                "route_mile": round(stop.station.route_mile, 1),
                "detour_miles": round(stop.station.detour_miles, 1),
                "price_per_gallon_usd": round(
                    stop.station.station.price_per_gallon_usd, PRICE_DECIMALS
                ),
                "gallons_purchased": round(stop.gallons_purchased, GALLON_DECIMALS),
                "cost_usd": float(cost),
            }
            for index, (stop, cost) in enumerate(zip(stops, costs[1:], strict=True), start=1)
        ],
        "summary": {
            "total_cost_usd": float(sum(costs, Decimal("0"))),
            "number_of_stops": len(stops),
            "gallons_purchased": round(fuel.gallons_purchased, GALLON_DECIMALS),
            "gallons_burned": round(fuel.gallons_burned, GALLON_DECIMALS),
        },
        "meta": {
            "cached": plan.cached,
            "routing_api_calls": plan.routing_api_calls,
            "timings_ms": plan.timings_ms,
        },
    }


def _station(stop: FuelStop) -> dict[str, Any]:
    station = stop.station.station
    return {
        "opis_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "lat": station.lat,
        "lon": station.lon,
    }


def _place(query: str, place: Place) -> dict[str, Any]:
    return {
        "query": query,
        "name": place.name,
        "state": place.state,
        "lat": place.lat,
        "lon": place.lon,
    }


def _cents(amount_usd: float) -> Decimal:
    return Decimal(str(amount_usd)).quantize(CENTS, rounding=ROUND_HALF_EVEN)
