# Fuel Route API

[![CI](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml/badge.svg)](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml)

A Django API that takes a start and finish in the USA. It returns the route, a map, the **cheapest** fuel stops for a truck with a 500-mile range at 10 mpg, and the total fuel cost.

**New York → Los Angeles:** 2,794 mi · 8 stops · $709.28 · **1 routing call** · 1.8 s cold (1.5 s of it is OSRM) · **2.5 ms cached**

Django 6.1.4 (latest stable) · DRF · OSRM (free, no key) · 156 offline tests

## Quick start

```bash
uv sync                                            # installs Python 3.14 and dependencies
uv run manage.py migrate && uv run manage.py load_stations
uv run manage.py runserver                         # http://localhost:8000
```

Or `docker compose up --build`, which runs the same app on Postgres 17 and Redis 7. With pip: `pip install -r requirements.txt` (Python 3.12+).

```bash
curl "http://localhost:8000/api/v1/route?start=New%20York,%20NY&finish=Los%20Angeles,%20CA"
```

Postman: import `postman/`, run the 8 requests in order, and open the **Visualize** tab for the map.

## API

`GET /api/v1/route?start=…&finish=…`. Inputs can be `City, ST`, `City, State` or `lat,lon` (all resolved offline), or a street address (Nominatim fallback, counted).

| Key | Contents |
|---|---|
| `route` | `distance_miles`, `duration_hours`, `geometry` (GeoJSON), `map_url` (Leaflet page) |
| `fuel_stops[]` | station, `route_mile`, `detour_miles`, `price_per_gallon_usd`, `fuel_on_arrival_gallons`, `gallons_purchased`, `cost_usd` |
| `summary` | `total_cost_usd` (sum of stops), `number_of_stops`, gallons: `start` + `purchased` − `burned` = `end` |
| `meta` | `cached`, `routing_api_calls`, `geocoding_api_calls`, `timings_ms` per stage, `dataset_version` |

Docs: http://localhost:8000/api/docs/ (Swagger) · Map: `/map?start=…&finish=…` (Esri tiles, no key; set `CARTO_BASEMAPS_API_KEY` in `.env` for CARTO tiles)

Errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json`:

| Status | When |
|---|---|
| 400 | Missing or invalid input; start = finish |
| 422 | Place not found, ambiguous, not in the USA or outside the 48 states; no road route; no station within 500 mi (gap miles given) |
| 502 / 503 / 504 | Routing service error / busy (429) or station data not loaded / timeout |

## How it works

```
request → resolve places (offline) → cache? ─ hit → response (0 calls, ~2 ms)
                                        └ miss → OSRM route (the 1 call) → stations within 10 mi
                                                 → exact optimizer → cache → response
```

- **Stations are placed once, offline.** `build_station_geodata` gives every station coordinates from public gazetteers and commits the result to `data/`. No station is ever geocoded during a request.
- **One routing call.** `routing/clients/osrm.py` is the only code that calls OSRM. Tests count the calls.
- **Corridor.** A KD-tree over the route (sampled every 0.5 mi) finds stations within 10 mi, with each one's route mile and detour.

## Why the plan is the cheapest

The optimizer (`routing/engine/fuel_optimizer.py`) solves the gas station problem exactly. Some cheapest plan always either fills the tank or buys just enough to reach the next stop ([Khuller et al., 2007](https://www.cs.umd.edu/projects/gas/)). A dynamic program over those choices finds it, with detours counted against both cost and range.

Two common shortcuts overpay on this example. Start full; A at mile 400 $3.00, B at 450 $4.00, C at 600 $2.50; finish at 1,000:

| Strategy | Cost |
|---|---|
| Fill up at the cheapest station in reach | $170 |
| Buy only each leg's fuel (a common "DP") | $160 |
| **This API**: 10 gal at A, 40 gal at C | **$130** |

A property test checks the optimizer against brute force on hundreds of random routes per run.

## Data decisions

| Rule | Count |
|---|---|
| Rows in the price file | 8,151 |
| Canadian rows dropped | 620 |
| US stations (unique OPIS ID) | 6,626 |
| Stations listed more than once (mean price used) | 568 (487 with different prices) |
| Placed at city centre: exact / close name / geocoder / not placed | 6,587 / 28 / 11 / 0 |

## Assumptions

| Assumption | Value |
|---|---|
| Starting tank | Full (50 gal), already paid; total counts fuel bought on the trip |
| Ending tank | As near empty as possible |
| Purchases | Any fraction of a gallon |
| Corridor | Stations ≤ 10 mi (straight line) from the route |
| Detour | 2 × distance to route × 1.3 road factor; uses fuel and range |
| Station location | City centre, so a few miles of error is possible |

## Performance

`uv run python scripts/benchmark.py` (server time, from India to the public OSRM server in Germany):

| Route | Miles | Stops | Cold | OSRM | Our compute | Cached p50 |
|---|---|---|---|---|---|---|
| New York → Los Angeles | 2,794 | 8 | 1,763 ms | 1,456 ms | 308 ms* | 2.5 ms |
| Miami → Seattle | 3,303 | 10 | 967 ms | 931 ms | 36 ms | 2.2 ms |
| Dallas → Atlanta | 786 | 1 | 347 ms | 330 ms | 18 ms | 2.6 ms |
| Chicago → Indianapolis | 180 | 0 | 266 ms | 256 ms | 10 ms | 0.9 ms |

\*Includes one-time warm-up on a process's first request.

## Tests

`uv run pytest`: 156 tests, offline, in five groups (behaviour, integration, property, extreme, chaos). The chaos tests feed random text, broken upstream responses and parallel requests, and require that the API never returns a 500. Full list: [TESTS.md](TESTS.md).

## Trade-offs and next steps

- **Public OSRM has no SLA** and allows 1 request/s. Self-hosting OSRM (one setting, `OSRM_BASE_URL`) would bring routing to about 10 ms.
- **City-level station locations.** 4,386 rows carry an exit number (`I-44, EXIT 283`), which OSM motorway-exit data can match. I checked the method; it is not built yet.
- **Prices have no dates**, so repeated stations use their mean. A live price feed would replace the CSV.
- Hours-of-service rules and a fuel reserve would make the plan more realistic for drivers.

## How I worked with AI

I built this with Claude Code. [`CLAUDE.md`](CLAUDE.md) and [`.claude/skills/`](.claude/skills) set the rules it followed: structure, naming, plain-English comments, allowed patterns and tests. I reviewed every change and own the code.

## Attribution

Routing: [OSRM](https://project-osrm.org/) (data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors) · Map tiles © Esri, or © [CARTO](https://carto.com/attributions) with a key · Places: [GeoNames](https://www.geonames.org/) (CC BY 4.0) · State outlines: US Census Bureau · Map: [Leaflet](https://leafletjs.com/). Details in [data/SOURCES.md](data/SOURCES.md).
