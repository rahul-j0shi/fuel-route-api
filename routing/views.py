"""HTML map page for a planned route. Uses the same service (and cache) as the API."""

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from routing.apis import present_route_plan
from routing.exceptions import FuelRouteError
from routing.services import plan_route

ESRI_TILES = {
    "url": (
        "https://server.arcgisonline.com/ArcGIS/rest/services/"
        "World_Street_Map/MapServer/tile/{z}/{y}/{x}"
    ),
    "attribution": (
        "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, USGS, NGA, OpenStreetMap contributors"
    ),
}
CARTO_TILES_URL = "https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png?key="
CARTO_ATTRIBUTION = (
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors '
    '&copy; <a href="https://carto.com/attributions">CARTO</a>'
)


def map_tiles() -> dict[str, str]:
    """Return the tile layer: CARTO if a key is set, otherwise Esri (no key needed)."""
    if settings.CARTO_BASEMAPS_API_KEY:
        return {
            "url": CARTO_TILES_URL + settings.CARTO_BASEMAPS_API_KEY,
            "attribution": CARTO_ATTRIBUTION,
        }
    return ESRI_TILES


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
        {"plan": present_route_plan(plan, request.build_absolute_uri()), "tiles": map_tiles()},
    )
