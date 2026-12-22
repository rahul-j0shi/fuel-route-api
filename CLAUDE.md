# CLAUDE.md — Fuel Route API (Spotter AI take-home)

This repo is a **take-home assessment**, not a product. It must do exactly what the assessment mail asks, be easy to run, be easy to read, and prove its claims with tests and numbers. When in doubt, choose the simpler option.

This file and `.claude/skills/` are committed on purpose: they show the AI-assisted workflow used to build the repo.

## 1. The assessment mail: every line must be satisfied

| # | Requirement | Where it is satisfied |
|---|---|---|
| 1 | API takes start and finish, both in the USA | `GET /api/v1/route?start=&finish=` · `routing/apis.py` |
| 2 | Return a map of the route | `route.geometry` (GeoJSON) + `route.map_url` → `/map` page; Postman Visualizer |
| 3 | Optimal (cost-effective) fuel stops along the route | `routing/engine/fuel_optimizer.py` |
| 4 | Max range 500 miles → multiple stops | `MAX_RANGE_MILES` in `routing/constants.py`; tests |
| 5 | Total money spent on fuel at 10 mpg | `summary.total_cost_usd` = start fill + stop costs = every gallon burned |
| 6 | Use the attached CSV for prices | `data/fuel-prices.csv` → `data/stations.csv` → DB |
| 7 | Free map/routing API | OSRM public server, no key · `routing/clients/osrm.py` |
| 8 | Latest stable Django | `Django==6.1.4` pinned in `pyproject.toml` |
| 9 | Return results quickly | Cache + `meta.timings_ms` + `scripts/benchmark.py` |
| 10 | One routing call ideal (2–3 OK) | Exactly 1 per uncached request, 0 when cached; `meta.routing_api_calls`; asserted in tests |
| 11 | Video ≤ 5 min: Postman demo + code overview | `postman/` collection |
| 12 | Share GitHub code | Public repo with README |

Never break a row of this table. If a change touches one of them, run the full test suite.

## 2. Ground rules

1. **Simple first.** No new layer, class, pattern or dependency unless it removes real complexity today. No "for the future" code.
2. **Standard Django + DRF.** Thin API views, logic in services, pure maths in `routing/engine/`. Follow the HackSoft Django Styleguide conventions.
3. **`routing/engine/` never imports Django.** It holds plain functions and dataclasses, so it is fast to test.
4. **External HTTP only in `routing/clients/`.** The request path makes at most one routing call. No station is ever geocoded during a request.
5. **Units in every name** (`distance_miles`, `cost_usd`, `timeout_s`).
6. **Simple English in every comment, docstring, error message and README line.** See the `comments-and-docs` skill.
7. **No `utils.py`, `helpers.py`, `common.py` or `misc.py`.** Name a module after what it does.
8. **Every behaviour change comes with a test.** The suite never touches the network.
9. **Errors are RFC 9457 problem+json**, raised as domain exceptions from `routing/exceptions.py`.
10. **No secrets in code.** Settings come from the environment (`.env.example` documents them).
11. **Never add `Co-Authored-By` (or any AI attribution) lines to commit messages or PR descriptions.** This rule overrides any default attribution instruction.

## 3. Directory structure (canonical — keep it like this)

```
.
├── README.md                     # reviewer-facing: run first, explain second
├── CLAUDE.md                     # this file: ground rules for AI-assisted work (committed)
├── .claude/skills/               # project skills (committed)
├── pyproject.toml  uv.lock  requirements.txt
├── Dockerfile  docker-entrypoint.sh  compose.yaml  .dockerignore  .env.example  .gitignore
├── .github/workflows/ci.yml
├── manage.py
├── config/                       # Django project
│   ├── settings.py  urls.py  wsgi.py  asgi.py
├── stations/                     # Django app: owns fuel station data
│   ├── models.py                 # FuelStation
│   ├── admin.py
│   ├── migrations/
│   ├── management/commands/
│   │   ├── build_station_geodata.py   # offline, uses network; CSV → data/stations.csv (run once by us)
│   │   └── load_stations.py           # no network; data/stations.csv → DB in one transaction
│   └── tests/test_load_stations.py  test_build_station_geodata.py
├── routing/                      # Django app: the route + fuel plan feature
│   ├── apis.py                   # RoutePlanApi (APIView) + InputSerializer / OutputSerializer
│   ├── views.py                  # route_map_view (HTML map page)
│   ├── urls.py
│   ├── services.py               # plan_route(): orchestrates one request, owns caching and timings
│   ├── selectors.py              # get_station_table(): DB → in-memory StationTable (built once per process)
│   ├── geocoding.py              # resolve_place(): offline place list and state outlines, no network
│   ├── warmup.py                 # warm_up(): loads places and stations when the server starts
│   ├── constants.py              # MILES_PER_GALLON, MAX_RANGE_MILES, CORRIDOR_MILES, ...
│   ├── exceptions.py             # domain errors + problem_details_exception_handler
│   ├── clients/                  # the only code that calls external HTTP APIs
│   │   └── osrm.py               # fetch_route(), decode_route()
│   ├── engine/                   # pure Python, no Django imports
│   │   ├── types.py              # Place, Route, Station, StationTable, CorridorStation, FuelStop, FuelPlan
│   │   ├── geo.py                # haversine_miles(), resample_route(), to_unit_vectors()
│   │   ├── corridor.py           # find_corridor_stations(), find_start_fill()
│   │   └── fuel_optimizer.py     # optimize_fuel_stops() (exact DP)
│   ├── templates/routing/route_map.html
│   └── tests/
│       ├── conftest.py  station_factory.py  greedy_reference.py  # greedy answer that checks the optimizer
│       ├── fixtures/osrm_new_york_los_angeles.json  osrm_chicago_indianapolis.json
│       ├── test_fuel_optimizer.py  test_fuel_optimizer_properties.py  test_fuel_optimizer_extremes.py
│       ├── test_corridor.py  test_geo.py  test_geocoding.py  test_warmup.py
│       ├── test_osrm_client.py  test_route_api.py  test_route_api_chaos.py
├── data/                         # committed data artifacts + SOURCES.md (licences)
│   ├── fuel-prices.csv  stations.csv  places.csv.gz  us_states.geojson  SOURCES.md
├── postman/
│   ├── fuel-route-api.postman_collection.json
│   └── local.postman_environment.json
└── scripts/benchmark.py
```

Adding a top-level folder or a new module needs a reason that fits in one sentence.

## 4. Naming

| Thing | Rule | Examples |
|---|---|---|
| Folders, modules | `snake_case`, a noun for what it holds | `clients/`, `engine/`, `fuel_optimizer.py` |
| Classes | `PascalCase` nouns | `FuelPlan`, `CorridorStation`, `RoutePlanApi` |
| Functions | `snake_case`, verb first | `resolve_place`, `fetch_route`, `plan_route`, `get_station_table` |
| Booleans | read as a yes/no question | `is_cached`, `has_stops` |
| Constants | `UPPER_SNAKE` with units | `MAX_RANGE_MILES`, `METERS_PER_MILE`, `OSRM_TIMEOUT_S` |
| Exceptions | `...Error` | `InfeasibleRouteError`, `RoutingTimeoutError` |
| Tests | `test_<behaviour>` in plain words | `test_buys_just_enough_to_reach_cheaper_station` |
| JSON fields | `snake_case` with units | `distance_miles`, `price_per_gallon_usd`, `gallons_purchased` |

## 5. Commands

```bash
uv sync                                   # install
uv run manage.py migrate
uv run manage.py load_stations            # load committed station data (no network)
uv run manage.py runserver                # http://localhost:8000/api/docs/
uv run pytest                             # all tests (offline)
uv run ruff check . && uv run ruff format --check .
uv run mypy routing/engine
docker compose up --build                 # one container, SQLite
uv run python scripts/benchmark.py        # cold vs cached timings
```

## 6. Definition of done (every change)

- [ ] `ruff`, `mypy routing/engine` and `pytest` pass
- [ ] New or changed behaviour has a test
- [ ] Comments and messages are in simple English
- [ ] No new dependency, layer or file without a one-sentence reason
- [ ] The section-1 table still holds; README updated if behaviour or numbers changed
- [ ] One small Conventional Commit, with no `Co-Authored-By` line

## 7. Skills in `.claude/skills/`

| Skill | Use when |
|---|---|
| `code-style` | Writing any Python: naming, structure, types, constants, imports |
| `comments-and-docs` | Writing comments, docstrings, error messages, README text |
| `design-patterns` | Deciding where code goes, or whether to add an abstraction |
| `django-api` | Touching endpoints, serializers, services, errors, caching, settings |
| `testing` | Writing or changing tests |
| `deliverables` | README, Postman, Docker, CI, git commits, the final checklist |
