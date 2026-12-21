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

from routing import constants
from routing.engine.types import Place
from routing.services import RoutePlan, plan_route

CENTS = Decimal("0.01")
NO_STOPS_NOTE = "The starting tank covers this trip, so no fuel stops are needed."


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
    fuel_on_arrival_gallons = serializers.FloatField()
    gallons_purchased = serializers.FloatField()
    cost_usd = serializers.FloatField()


class RouteOutputSerializer(serializers.Serializer):
    distance_miles = serializers.FloatField()
    duration_hours = serializers.FloatField()
    geometry = serializers.JSONField(help_text="GeoJSON LineString, simplified for display")
    map_url = serializers.URLField()


class SummaryOutputSerializer(serializers.Serializer):
    total_cost_usd = serializers.FloatField(help_text="Sum of the stop costs, in USD")
    number_of_stops = serializers.IntegerField()
    gallons_start = serializers.FloatField()
    gallons_purchased = serializers.FloatField()
    gallons_burned = serializers.FloatField(help_text="Route miles plus detours, at 10 mpg")
    gallons_end = serializers.FloatField()
    note = serializers.CharField(allow_null=True)


class MetaOutputSerializer(serializers.Serializer):
    cached = serializers.BooleanField()
    routing_api_calls = serializers.IntegerField()
    geocoding_api_calls = serializers.IntegerField()
    candidate_stations = serializers.IntegerField()
    timings_ms = serializers.DictField(child=serializers.FloatField())
    dataset_version = serializers.CharField()


class RoutePlanApi(APIView):
    """GET /api/v1/route: the route and the cheapest fuel stops between two US places."""

    class InputSerializer(serializers.Serializer):
        start = serializers.CharField(
            max_length=200, help_text="'City, ST', 'City, State', 'lat,lon' or an address"
        )
        finish = serializers.CharField(max_length=200, help_text="Same formats as start")

    class OutputSerializer(serializers.Serializer):
        start = PlaceOutputSerializer()
        finish = PlaceOutputSerializer()
        route = RouteOutputSerializer()
        fuel_stops = FuelStopOutputSerializer(many=True)
        summary = SummaryOutputSerializer()
        assumptions = serializers.DictField()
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

    `total_cost_usd` is the sum of the rounded stop costs, so the numbers always add up.
    """
    fuel = plan.fuel_plan
    stop_costs = [_cents(stop.cost_usd) for stop in fuel.stops]
    return {
        "start": _place(plan.start_query, plan.start),
        "finish": _place(plan.finish_query, plan.finish),
        "route": {
            "distance_miles": round(plan.distance_miles, 1),
            "duration_hours": round(plan.duration_s / 3600, 1),
            "geometry": {"type": "LineString", "coordinates": plan.geometry_lon_lat},
            "map_url": map_url,
        },
        "fuel_stops": [
            {
                "sequence": index,
                "station": {
                    "opis_id": stop.station.station.opis_id,
                    "name": stop.station.station.name,
                    "address": stop.station.station.address,
                    "city": stop.station.station.city,
                    "state": stop.station.station.state,
                    "lat": stop.station.station.lat,
                    "lon": stop.station.station.lon,
                },
                "route_mile": round(stop.station.route_mile, 1),
                "detour_miles": round(stop.station.detour_miles, 1),
                "price_per_gallon_usd": round(stop.station.station.price_per_gallon_usd, 3),
                "fuel_on_arrival_gallons": round(stop.fuel_on_arrival_gallons, 2),
                "gallons_purchased": round(stop.gallons_purchased, 2),
                "cost_usd": float(cost),
            }
            for index, (stop, cost) in enumerate(zip(fuel.stops, stop_costs, strict=True), start=1)
        ],
        "summary": {
            "total_cost_usd": float(sum(stop_costs, Decimal("0"))),
            "number_of_stops": len(fuel.stops),
            "gallons_start": round(fuel.gallons_start, 2),
            "gallons_purchased": round(fuel.gallons_purchased, 2),
            "gallons_burned": round(fuel.gallons_burned, 2),
            "gallons_end": round(fuel.gallons_end, 2),
            "note": None if fuel.stops else NO_STOPS_NOTE,
        },
        "assumptions": {
            "miles_per_gallon": constants.MILES_PER_GALLON,
            "max_range_miles": constants.MAX_RANGE_MILES,
            "tank_gallons": constants.TANK_CAPACITY_GALLONS,
            "start_tank": "full, already paid for",
            "corridor_miles": constants.CORRIDOR_MILES,
            "detour_road_factor": constants.DETOUR_ROAD_FACTOR,
            "duplicate_station_prices": "mean",
        },
        "meta": {
            "cached": plan.cached,
            "routing_api_calls": plan.routing_api_calls,
            "geocoding_api_calls": plan.geocoding_api_calls,
            "candidate_stations": plan.candidate_stations,
            "timings_ms": plan.timings_ms,
            "dataset_version": plan.dataset_version,
        },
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
