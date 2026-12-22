# Fuel Route API

[![CI](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml/badge.svg)](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml)

Give it a start and a finish in the USA. It returns the route, a map, the **cheapest fuel stops** for a truck (500-mile range, 10 mpg) and the **total fuel cost**.

> **New York → Los Angeles:** 2,794 mi · 8 stops · $709.28 · **1 routing call** · under 5 ms when cached

## Run it

```bash
uv sync
uv run manage.py migrate && uv run manage.py load_stations
uv run manage.py runserver
```

Or with Docker (Postgres + Redis): `docker compose up --build`

## Try it

```bash
curl "http://localhost:8000/api/v1/route?start=New%20York,%20NY&finish=Los%20Angeles,%20CA"
```

- **Map:** http://localhost:8000/map?start=New%20York,%20NY&finish=Los%20Angeles,%20CA
- **API docs:** http://localhost:8000/api/docs/
- **Postman:** import the `postman/` folder and run the 8 requests. The **Visualize** tab shows the map.

## What you get back

```json
{
  "route":      { "distance_miles": 2793.9, "geometry": { "type": "LineString", "...": "..." }, "map_url": "..." },
  "fuel_stops": [ { "station": { "name": "SHEETZ #791", "city": "North Jackson", "state": "OH" },
                    "route_mile": 400.0, "price_per_gallon_usd": 3.066, "gallons_purchased": 35.89, "cost_usd": 110.04 } ],
  "summary":    { "total_cost_usd": 709.28, "number_of_stops": 8, "gallons_purchased": 232.74 },
  "meta":       { "routing_api_calls": 1, "cached": false, "timings_ms": { "routing": 581.2, "optimize": 18.0 } }
}
```

## How it meets the brief

| The brief asks | This API |
|---|---|
| Start and finish in the USA | `"City, ST"`, `"lat,lon"`, or a big US city alone (`"Chicago"`). Places outside the USA get a clear error, and a small-town name alone (`"Toronto"`) asks for the state |
| A map of the route | GeoJSON in the response, plus a map page with the numbered stops |
| Cost-effective fuel stops | Provably cheapest plan (see below), detours included |
| 500-mile range, 10 mpg | No leg is longer than 500 miles; the total is the sum of the stops |
| Use the price file | It is the only price source (6,626 US stations) |
| Free map and routing API | OSRM: free, no key |
| Latest stable Django | Django 6.1.4 |
| Fast | 19–42 ms of our own work plus the OSRM call; under 5 ms when cached |
| Few routing calls | Exactly **1** per new trip, **0** when cached (even under parallel load). Tests prove it |

## How it works

1. **Places** are looked up offline, so there's no network call for `"City, ST"` or `"lat,lon"`.
2. **One call to OSRM** gets the road route.
3. **Stations** were given map positions once, ahead of time (`data/stations.csv`). Those within 10 miles of the route are found with a KD-tree.
4. **The optimizer** picks where to stop and how much to buy. At each stop it either fills the tank or buys just enough to reach the next stop. That rule is known to find the cheapest plan ([Khuller et al.](https://www.cs.umd.edu/projects/gas/)).
5. **The answer is cached**, so the same trip again needs no outside calls.

Why the method matters (brief-style example: A at mile 400 $3.00, B at 450 $4.00, C at 600 $2.50, finish at 1,000):

| Strategy | Cost |
|---|---|
| Fill up at the cheapest station in reach | $170 |
| Buy only enough for each leg | $160 |
| **This API** | **$130** |

## Speed

> **Where the time goes on a new trip:** 95–99% is the one call to the free public OSRM server (run by volunteers in Germany, shared by everyone, no speed guarantee). It takes 0.3–2.8 s depending on distance and its load. Our own code takes 19–42 ms. Every response shows the split in `meta.timings_ms` (`routing` = OSRM).

Measured through Docker (gunicorn, Postgres, Redis):

| Case | Time |
|---|---|
| Same trip again (cached, no OSRM call) | **4.6 ms** p50 · 10.5 ms p99 |
| New trip: our own work | **19–42 ms** (any length, coast to coast included) |
| New trip: total | 0.4–1.8 s typical, almost all of it OSRM |
| Under load, cached (50 at once, `hey`) | **1,490 req/s** · p50 18.5 ms · p99 96 ms · 5,000/5,000 OK |
| Under load, new trips (32 at once) | 178 trips/s · never a 500, even with OSRM failing 30% of the time |

With a self-hosted OSRM (set `OSRM_BASE_URL`), a new trip would take about 30–50 ms in total.
Run it yourself: `uv run python scripts/benchmark.py` (single trips) or `scripts/load_test.py` (load).

## Tests

`uv run pytest`: 168 offline tests. They cover the brief's rules, the optimizer against brute force, extreme inputs, and chaos tests (garbage input, failing services, parallel requests; never a 500). Full list: [TESTS.md](TESTS.md).

## Assumptions and limits

- The truck **starts with an empty tank** and buys its first fuel at the start, so the total pays for every gallon the trip burns. The price file lists truck stops, not every station, so that fuel is priced at the **nearest listed station**. The response shows which one and how far away it is (`start_fill`).
- Stations sit at their **city centre** (the price file has no coordinates), so detours are estimates.
- The price file has only **8 stations in California**, all near the Mexican border. Routes along I-5 (for example Seattle → San Diego) get an error naming the gap.
- The free OSRM server sets the speed of new trips and allows about 1 request per second. In production you'd self-host it (`OSRM_BASE_URL`).

## Built with AI

Built with Claude Code, following the rules in [`CLAUDE.md`](CLAUDE.md) and [`.claude/skills/`](.claude/skills). I reviewed every change.

---

Data: OSRM / © OpenStreetMap contributors · GeoNames (CC BY 4.0) · US Census · Map tiles © Esri. See [data/SOURCES.md](data/SOURCES.md).
