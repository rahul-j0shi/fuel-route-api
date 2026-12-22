---
name: testing
description: Testing rules for the Fuel Route API assessment repo - what to test, file names, fixtures, mocking OSRM with respx, the Hypothesis property test, and the required edge cases. Use when writing or changing tests, or before claiming a change works.
---

# Testing: Fuel Route API

Tests prove the assessment requirements and the brief's edge cases. Don't write them to chase coverage numbers. The suite must run **offline** in a few seconds.

## Tools

`pytest`, `pytest-django`, `hypothesis`, `respx` (mocks `httpx`). Run with `uv run pytest`. Live tests (real OSRM) are marked `@pytest.mark.live` and skipped by default.

## Test categories (every test belongs to one)

| Category | Purpose | Files |
|---|---|---|
| Behaviour | What the brief asks for, plus the named traps | `test_fuel_optimizer.py`, `test_geocoding.py`, `test_corridor.py`, `test_route_api.py`, `test_load_stations.py` |
| Property | The optimizer equals brute force on thousands of random routes | `test_fuel_optimizer_properties.py` |
| Extreme | Boundaries and limits: 0 or 5,000 stations, exact 500 mi, tiny/huge routes, extreme prices and detours, speed budgets | `test_*_extremes.py` |
| Chaos | Garbage input and a failing OSRM: random strings, broken JSON, timeouts, 429/5xx, dropped connections. **The API must never return a 500 or crash** | `test_*_chaos.py` |
| Integration | The full HTTP API with OSRM replaced by a recorded response | `test_route_api.py` |

## Files and what each proves

| File | Proves |
|---|---|
| `routing/tests/test_fuel_optimizer.py` | The named traps, edge cases and totals (list below) |
| `routing/tests/test_fuel_optimizer_properties.py` | Hypothesis: `optimize_fuel_stops` == the exhaustive oracle on random small cases; == the greedy when detours are 0 |
| `routing/tests/test_corridor.py` | Route mile and detour on a synthetic straight route; stations past either end, or outside the corridor, are excluded |
| `routing/tests/test_geo.py` | Haversine on known city pairs; resampling keeps total length |
| `routing/tests/test_geocoding.py` | Normalisation, state names vs codes, ambiguous names, `lat,lon`, common spellings (`D.C.`, `Dallas TX`, `..., USA`), `Toronto, ON` rejected, bare `Toronto` asks for a state, Anchorage/Honolulu out of coverage |
| `routing/tests/test_osrm_client.py` | URL and params, meters → miles, `NoRoute` → 422, timeout → 504, 5xx → 502 |
| `routing/tests/test_route_api.py` | Full API using the recorded fixture: 200 schema, **exactly 1 OSRM call**, second call cached with 0 calls, every error is problem+json with the right status |
| `stations/tests/test_build_station_geodata.py` | A real town beats a same-name hamlet, unsettled towns are reported, and stations sit next to the highway in their address |
| `stations/tests/test_load_stations.py` | Cleaning rules (Canada dropped, whitespace trimmed, mean price), idempotent rerun, all-or-nothing transaction |

## Required optimizer tests (names are fixed)

- `test_shortcut_trap_costs_130_not_170`: start full; A@400 $3.00, B@450 $4.00, C@600 $2.50; route 1,000 mi.
- `test_per_leg_dp_trap_costs_130_not_160`: same instance, same answer.
- `test_carry_over_trap_costs_280_not_300`: A@0 $3, B@300 $4, C@600 $3; route 900 mi; start with only enough fuel to reach A.
- `test_detour_trap_prefers_on_route_station`
- `test_short_trip_pays_for_every_gallon_it_burns`
- `test_station_exactly_500_miles_ahead_is_reachable`
- `test_gap_longer_than_range_raises_infeasible_route_error` (checks the gap miles in the error)
- `test_stop_costs_sum_to_total_cost`
- `test_gallon_ledger_balances` (start + purchased − burned = end)
- `test_no_leg_exceeds_max_range`

## Fixtures

- `routing/tests/fixtures/osrm_new_york_los_angeles.json`: one real OSRM response, recorded once. Also add a short route (for example Chicago → Indianapolis) for the 0-stop API test.
- A small station table for API tests, loaded with `load_stations` from a tiny CSV fixture, or built in a `conftest.py` fixture.
- Clear the cache between tests (autouse fixture).

## Style

- Test names describe behaviour in plain words.
- Arrange / act / assert, separated by blank lines. One behaviour per test.
- Use exact numbers in asserts (`pytest.approx(130.0)`) and explain hand-worked numbers in a one-line comment.
- No sleeps, no network, no reliance on test order.

## Before saying "done"

Run `uv run pytest`, `uv run ruff check .` and `uv run mypy routing/engine`, and read the output. Report failures as they are.
