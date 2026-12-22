"""HTML map page for a planned route. Uses the same service (and cache) as the API."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from routing.apis import present_route_plan
from routing.exceptions import FuelRouteError
from routing.services import plan_route


def route_map_view(request: HttpRequest) -> HttpResponse:
    """GET /map?start=&finish=: the route and its fuel stops on a Leaflet map."""
    start = request.GET.get("start", "")
    finish = request.GET.get("finish", "")
    try:
        plan = plan_route(start, finish)
    except FuelRouteError as error:
        context = {"error_title": error.title, "error_detail": error.detail}
        return render(request, "routing/route_map.html", context, status=error.status)
    return render(
        request,
        "routing/route_map.html",
        {"plan": present_route_plan(plan, request.build_absolute_uri())},
    )
