# Fuel Route API

[![CI](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml/badge.svg)](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml)

Give it a start and a finish in the USA. It returns the route, a map, the **cheapest fuel stops** for a truck (500-mile range, 10 mpg) and the **total fuel cost**.

> **New York → Los Angeles:** 2,794 mi · 9 stops · $864.37 for all 282.8 gallons burned · **1 routing call** · about 3 ms when cached

## Run it

```bash
uv sync
uv run manage.py migrate && uv run manage.py load_stations
uv run manage.py runserver
```

No `uv`? With Python 3.12 or newer: `pip install -r requirements.txt`, then the same commands without `uv run` (`python manage.py ...`).

Or with Docker (one container, SQLite): `docker compose up --build`

## Try it

```bash
curl "http://localhost:8000/api/v1/route?start=New%20York,%20NY&finish=Los%20Angeles,%20CA"
```

- **Map:** http://localhost:8000/map?start=New%20York,%20NY&finish=Los%20Angeles,%20CA
- **API docs:** http://localhost:8000/api/docs/
- **Postman:** import the `postman/` folder and run the 9 requests. The **Visualize** tab shows the map.

## What you get back

```json
{
  "route":      { "distance_miles": 2793.9, "geometry": { "type": "LineString", "...": "..." }, "map_url": "..." },
  "start_fill": { "price_from_station": { "name": "DELTA", "city": "Jersey City", "state": "NJ" },
                  "price_from_station_miles": 3.9, "price_per_gallon_usd": 3.239, "gallons_purchased": 6.635, "cost_usd": 21.49 },
  "fuel_stops": [ { "sequence": 1, "station": { "name": "ACI TRUCK STOP", "city": "Columbia", "state": "NJ" },
                    "route_mile": 66.0, "price_per_gallon_usd": 3.079, "gallons_purchased": 33.61, "cost_usd": 103.48 } ],
  "summary":    { "total_cost_usd": 864.37, "number_of_stops": 9, "gallons_purchased": 282.809, "gallons_burned": 282.809 },
  "meta":       { "routing_api_calls": 1, "cached": false, "timings_ms": { "routing": 1454.46, "decode": 47.59, "optimize": 31.48 } }
}
```

Errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json`, with a `detail` in plain English:

| Status | Error | When |
|---|---|---|
| 400 | <a id="errors-invalid-query"></a>`invalid-query` | A place is missing, empty or too long, or start and finish are the same |
| 422 | <a id="errors-place-not-found"></a>`place-not-found` | No US place has that name |
| 422 | <a id="errors-ambiguous-place"></a>`ambiguous-place` | The name needs a state, for example `Springfield` (`candidates` lists some) |
| 422 | <a id="errors-outside-coverage"></a>`outside-coverage` | The place is outside the 48 contiguous states |
| 422 | <a id="errors-no-route"></a>`no-route` | No road joins the two places |
| 422 | <a id="errors-infeasible-route"></a>`infeasible-route` | The price file has a gap longer than one tank (`gap_start_mile`, `gap_end_mile`) |
| 502 | <a id="errors-routing-upstream-error"></a>`routing-upstream-error` | OSRM failed |
| 503 | <a id="errors-routing-rate-limited"></a>`routing-rate-limited` | OSRM is busy |
| 503 | <a id="errors-station-data-missing"></a>`station-data-missing` | `load_stations` has not been run |
| 504 | <a id="errors-routing-timeout"></a>`routing-timeout` | OSRM did not answer in time |
| 500 | <a id="errors-internal-error"></a>`internal-error` | A bug on our side |

## How it meets the brief

| The brief asks | This API |
|---|---|
| Start and finish in the USA | `"City, ST"`, `"City ST"`, `"lat,lon"`, or a big US city alone (`"Chicago"`). Places outside the USA get a clear error, and a name alone that could mean another place (`"Toronto"`, `"Vancouver"`) asks for the state |
| A map of the route | GeoJSON in the response, plus a map page with the numbered stops |
| Cost-effective fuel stops | The cheapest plan for the estimated station positions (see below), detours included |
| 500-mile range, 10 mpg | No leg is longer than 500 miles |
| Total money spent on fuel | `summary.total_cost_usd` pays for every gallon the trip burns: the fuel bought at the start plus every stop |
| Use the price file | It is the only price source (6,626 US stations) |
| Free map and routing API | OSRM: free, no key |
| Latest stable Django | Django 6.1.4 |
| Fast | 12–102 ms of our own work plus the OSRM call; about 3 ms when cached |
| Few routing calls | Exactly **1** per new trip, **0** when cached. Tests prove it |

## How it works

1. **Places** are looked up offline, from a list of US places and state outlines. No network call.
2. **One call to OSRM** gets the road route.
3. **Stations** were given map positions once, ahead of time (`data/stations.csv`). Those within 10 miles of the route are found with a KD-tree. The truck starts empty, so its first fuel is bought at the start, at the price of the nearest listed station.
4. **The optimizer** picks where to stop and how much to buy. At each stop it either fills the tank or buys just enough to reach the next stop. That rule is known to find the cheapest plan ([Khuller et al.](https://www.cs.umd.edu/projects/gas/)).
5. **The answer is cached**, so the same trip again needs no outside calls.

Why the method matters (brief-style example: A at mile 400 $3.00, B at 450 $4.00, C at 600 $2.50, finish at 1,000):

| Strategy | Cost |
|---|---|
| Fill up at the cheapest station in reach | $170 |
| Buy only enough for each leg | $160 |
| **This API** | **$130** |

A real one: Dallas → Houston buys 1.8 gallons in Dallas at $2.864, then stops at mile 17 and buys the rest at $2.756. That costs $66.59 instead of $68.74.

## Speed

> **Where the time goes on a new trip:** 90–95% is the one call to the free public OSRM server (run by volunteers, shared by everyone, no speed guarantee). It took 0.25–1.6 s in these runs, depending on distance and its load. Our own code takes 12–102 ms, and that includes decoding the route. Every response shows the split in `meta.timings_ms` (`routing` = OSRM only).

Measured with `uv run python scripts/benchmark.py` (server time, real OSRM, 20 cached calls per route):

| Route | Miles | Stops | New trip | OSRM | Our code | Cached p50 | Cached p95 |
|---|---|---|---|---|---|---|---|
| New York, NY → Los Angeles, CA | 2,794 | 9 | 1,700 ms | 1,598 ms | 102 ms | 2.8 ms | 3.6 ms |
| Miami, FL → Seattle, WA | 3,303 | 11 | 772 ms | 694 ms | 78 ms | 2.7 ms | 3.4 ms |
| Dallas, TX → Atlanta, GA | 786 | 2 | 436 ms | 405 ms | 31 ms | 2.2 ms | 2.8 ms |
| Chicago, IL → Indianapolis, IN | 180 | 0 | 262 ms | 250 ms | 12 ms | 2.1 ms | 3.1 ms |

## Tests

`uv run pytest`: 231 offline tests. They cover the brief's rules, the optimizer against brute force, extreme inputs, and chaos tests (garbage input and a failing OSRM; never a 500).

## Assumptions and limits

- The truck **starts with an empty tank** and buys its first fuel at the start, so the total pays for every gallon the trip burns. The price file lists truck stops, not every station, so that fuel is priced at the **nearest listed station**. The response shows which one and how far away it is (`start_fill`).
- Stations sit at their **city centre** (the price file has no coordinates), so detours are estimates, and the map shows each stop downtown rather than at the exit. When a state has several places with the same name, the real town in the US Census list is used. Where the lists cannot settle the name or pick the wrong place (27 towns and 1 station), the position is set by hand: the same-name place that best fits the highway in the station's own address.
- **487 US station IDs are listed more than once with different prices**, and nothing in the file says which price is current. We use the mean. The typical gap between the listings is $0.10 (median).
- The plan minimises **fuel cost only**. There is no cost per stop, so it may stop twice close together to buy a few cheaper gallons (Miami → Seattle buys 4 gallons at one stop).
- The price file has only **8 stations in California**, all near the Mexican border. Routes along I-5 (for example Seattle → San Diego) get an error naming the gap.
- The free OSRM server sets the speed of new trips and allows about 1 request per second. In production you'd self-host it (`OSRM_BASE_URL`).

## Built with AI

Built with Claude Code, following the rules in [`CLAUDE.md`](CLAUDE.md) and [`.claude/skills/`](.claude/skills). I reviewed every change.

---

Data: OSRM / © OpenStreetMap contributors · GeoNames (CC BY 4.0) · US Census · Map tiles © Esri. See [data/SOURCES.md](data/SOURCES.md).
