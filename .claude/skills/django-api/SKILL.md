---
name: django-api
description: How the Django/DRF parts of the Fuel Route API assessment repo are built - endpoint, serializers, services, errors, caching, timings, settings, models, management commands, the map page. Use when touching anything under config/, routing/ (outside engine/) or stations/.
---

# Django API conventions: Fuel Route API

Stack: Django 6.1.4, DRF, drf-spectacular, django-environ, httpx. Follow the HackSoft Django Styleguide.

## The endpoint

```
GET /api/v1/route?start=<place>&finish=<place>
```

- `routing/apis.py` → `class RoutePlanApi(APIView)` with nested `InputSerializer` and `OutputSerializer` (plain `serializers.Serializer`, not `ModelSerializer`).
- The view does three things: validate input → call `services.plan_route(...)` → serialize output. No logic in the view.
- Document it with `@extend_schema` so `/api/docs/` (Swagger) and `/api/schema/` show params, the response and errors.
- Accepted place formats, all offline: `"City, ST"`, `"City, State"`, `"City ST"` (with or without a trailing `USA`), `"lat,lon"`, or a big US city alone (at least 250,000 people and clearly the main place with that name). Anything else is a 422 that says which formats work.

## Response shape (keep field names stable; they are the contract)

Top-level keys, in this order: `start`, `finish`, `route`, `start_fill`, `fuel_stops`, `summary`, `meta`. (Assumptions live in the README. The truck starts empty; `start_fill` is the fuel bought at the start, priced at the nearest listed station.)

- `route`: `distance_miles`, `geometry` (GeoJSON LineString, simplified), `map_url`
- `start_fill`: `price_from_station{...}`, `price_from_station_miles`, `price_per_gallon_usd`, `gallons_purchased`, `cost_usd`
- `fuel_stops[]`: `sequence`, `station{opis_id,name,address,city,state,lat,lon}`, `route_mile`, `detour_miles`, `price_per_gallon_usd`, `gallons_purchased`, `cost_usd`
- `summary`: `total_cost_usd`, `number_of_stops`, `gallons_purchased`, `gallons_burned`
- `meta`: `cached`, `routing_api_calls`, `timings_ms{geocode,routing,decode,corridor,optimize,total}`

Rounding happens only in the output serializer: money to 2 dp, prices to 5 dp, gallons to 3 dp (so gallons × price matches the cost), miles to 1 dp. `total_cost_usd` is the sum of the rounded stop costs.

## Services

`routing/services.py::plan_route(start_query: str, finish_query: str) -> RoutePlan`:
1. Build the cache key from the resolved coordinates, `CACHE_FORMAT_VERSION` and `dataset_version`.
2. On a cache hit, return the plan with `cached=True` and 0 calls.
3. Otherwise: `resolve_place` ×2 → `fetch_route` (**the only routing call**) → `decode_route` → `find_corridor_stations` → `optimize_fuel_stops`.
4. Time each step with `StageTimer`, count external calls, store the plan in the cache (TTL `ROUTE_CACHE_TTL_S`, default 24 h).

## Errors

- Raise domain exceptions from `routing/exceptions.py`. Each has `status`, `slug`, `title`. Every slug has a row in the README error table, because `type` links to it.
- `problem_details_exception_handler` (set in `REST_FRAMEWORK["EXCEPTION_HANDLER"]`) turns domain and DRF errors into RFC 9457 `application/problem+json`.
- Status codes: 400 bad input or same start/finish · 422 place not found / ambiguous / not in the US / outside coverage / no route / infeasible gap · 502 routing error · 503 station data not loaded or OSRM rate limit (with `Retry-After`) · 504 routing timeout.
- Never leak stack traces. Unknown errors → 500 with a generic message, logged in full.

## External clients (`routing/clients/`)

- One module-level `httpx.Client` per client module (keep-alive, gzip), with timeouts `connect=3 s`, `read=10 s`, and a `User-Agent` naming the project.
- OSRM: `GET {OSRM_BASE_URL}/route/v1/driving/{lon},{lat};{lon},{lat}?overview=full&geometries=polyline`. Convert meters → miles with `METERS_PER_MILE`. Map `NoRoute` → `NoRouteError`, HTTP 429 → `RoutingRateLimitedError`, timeouts → `RoutingTimeoutError`, other failures → `RoutingUpstreamError`.

## Models and commands (`stations/`)

- `FuelStation`: `opis_id` (unique), `name`, `address`, `city`, `state` (indexed), `rack_id`, `price_per_gallon_usd` (`DecimalField(max_digits=8, decimal_places=5)`), `price_observations`, `lat`, `lon`, `location_precision` (choices). Add `Meta.indexes` and constraints that are actually used, and a `__str__`.
- `load_stations`: reads `data/stations.csv`, runs in one `transaction.atomic()`, upserts by `opis_id`, deletes rows no longer present, prints counts and `dataset_version`. No network.
- `build_station_geodata`: offline-only build step that uses the network (documented in the README). Never runs during a request or a test.

## Settings (`config/settings.py`, one file)

- `django-environ`; every setting has a safe local default; documented in `.env.example`.
- `DATABASES` from `DATABASE_URL` (default SQLite, also in Docker).
- `CACHES` from `CACHE_URL` (default LocMem; Docker runs one gunicorn worker, so every request shares it).
- `GZipMiddleware` and `whitenoise` on. `DEBUG=False` by default in Docker.

## Station table (`routing/selectors.py`)

`get_station_table()` is wrapped in `functools.cache`: built once per process from `FuelStation`, with `dataset_version` = short SHA-256 of the ordered `(opis_id, price)` values. An empty table raises `StationDataMissingError` (503: "Station data is not loaded. Run `manage.py load_stations`."). Restart the server after reloading data.

## Map page

`routing/views.py::route_map_view` → `GET /map?start=&finish=` calls `plan_route` (a cache hit after the API call) and renders `routing/route_map.html` (on error it shows the problem title and detail in plain text). Data goes in via `json_script`, Leaflet comes from cdnjs with SRI, and the OSM tile attribution is shown. No JS build, no framework.
