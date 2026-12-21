---
name: code-style
description: Python code style for the Fuel Route API assessment repo. Use when writing or editing any Python file here, for naming, module placement, types, constants, imports and function size.
---

# Code style: Fuel Route API

The reader is a busy Spotter reviewer, and the code should read like a clear explanation. Prefer plain, obvious code over clever code.

## Formatting

- `ruff format`, line length 100. `ruff check` must be clean (rules: E, F, I, B, UP, SIM, DJ).
- Imports: standard library, third party, then local, sorted by ruff. Absolute imports only (`from routing.engine.geo import haversine_miles`).
- No wildcard imports, no unused code, no `print` (use `logging`).

## Naming

- Verb-first functions that say what they return: `resolve_place`, `fetch_route`, `find_corridor_stations`, `optimize_fuel_stops`, `plan_route`, `get_station_table`.
- **Units in names** for every quantity: `distance_miles`, `detour_miles`, `duration_s`, `price_per_gallon_usd`, `cost_usd`, `fuel_gallons`, `timeout_s`. Never a bare `distance`, `price` or `time`.
- Domain words only: route, stop, leg, corridor, detour, route mile, tank, range, station. No `data`, `info`, `obj`, `item`, `tmp`, `res`.
- One-letter names only for maths indices (`i`, `j`), and only inside `routing/engine/fuel_optimizer.py` where the docstring defines them.
- No `utils.py` / `helpers.py` / `common.py`. Put a function in the module named for what it does.

## Where code goes

| Code | Place |
|---|---|
| HTTP request/response, serializers | `routing/apis.py` |
| Orchestration of one request, caching, timings | `routing/services.py` |
| Reading the DB | `routing/selectors.py` |
| Calls to OSRM / Nominatim | `routing/clients/` |
| Maths, geometry, optimisation | `routing/engine/` (**no Django imports**) |
| Numbers that describe the vehicle or the model | `routing/constants.py` |

## Types and values

- Type hints on every function signature. `mypy routing/engine` must pass.
- Domain values are `@dataclass(frozen=True, slots=True)` in `routing/engine/types.py`.
- Use `float` inside the engine and `Decimal` only when rounding money for output.
- Return values, don't mutate arguments. No global mutable state, except the process-wide station table and HTTP client, which are created once and never changed.

## Size and shape

- A function does one thing and fits on one screen (~40 lines). If it needs a comment to separate "steps", split it.
- Guard clauses first, then the main path. Avoid deep nesting (max 3 levels).
- No magic numbers: use a named constant from `routing/constants.py`.
- Raise a domain exception from `routing/exceptions.py`; never return `None` to mean "error".

## Example

```python
def haversine_miles(a: GeoPoint, b: GeoPoint) -> float:
    """Return the great-circle distance between two points, in miles."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a.lat, a.lon, b.lat, b.lon))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(h))
```
