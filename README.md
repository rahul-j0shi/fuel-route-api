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
                  "price_from_station_miles": 3.9, "price_per_gallon_usd": 3.239, "gallons_purchased": 6.63, "cost_usd": 21.49 },
  "fuel_stops": [ { "sequence": 1, "station": { "name": "ACI TRUCK STOP", "city": "Columbia", "state": "NJ" },
                    "route_mile": 66.0, "price_per_gallon_usd": 3.079, "gallons_purchased": 33.61, "cost_usd": 103.48 } ],
  "summary":    { "total_cost_usd": 864.37, "number_of_stops": 9, "gallons_purchased": 282.81, "gallons_burned": 282.81 },
  "meta":       { "routing_api_calls": 1, "cached": false, "timings_ms": { "routing": 1180.0, "optimize": 18.0 } }
}
```

## How it meets the brief

| The brief asks | This API |
|---|---|
| Start and finish in the USA | `"City, ST"`, `"lat,lon"`, or a big US city alone (`"Chicago"`). Places outside the USA get a clear error, and a small-town name alone (`"Toronto"`) asks for the state |
| A map of the route | GeoJSON in the response, plus a map page with the numbered stops |
| Cost-effective fuel stops | The cheapest plan for the estimated station positions (see below), detours included |
| 500-mile range, 10 mpg | No leg is longer than 500 miles |
| Total money spent on fuel | `summary.total_cost_usd` pays for every gallon the trip burns: the fuel bought at the start plus every stop |
| Use the price file | It is the only price source (6,626 US stations) |
| Free map and routing API | OSRM: free, no key |
| Latest stable Django | Django 6.1.4 |
| Fast | 8–60 ms of our own work plus the OSRM call; about 3 ms when cached |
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

## Speed

> **Where the time goes on a new trip:** 95–99% is the one call to the free public OSRM server (run by volunteers, shared by everyone, no speed guarantee). It took 0.25–1.4 s in these runs, depending on distance and its load. Our own code takes 8–60 ms. Every response shows the split in `meta.timings_ms` (`routing` = OSRM).

Measured with `uv run python scripts/benchmark.py` (server time, real OSRM, 20 cached calls per route):

| Route | Miles | Stops | New trip | OSRM | Our code | Cached p50 | Cached p95 |
|---|---|---|---|---|---|---|---|
| New York, NY → Los Angeles, CA | 2,794 | 9 | 1,240 ms | 1,180 ms | 60 ms | 2.9 ms | 3.4 ms |
| Miami, FL → Seattle, WA | 3,303 | 11 | 877 ms | 841 ms | 36 ms | 3.0 ms | 3.4 ms |
| Dallas, TX → Atlanta, GA | 786 | 2 | 543 ms | 523 ms | 20 ms | 2.2 ms | 3.1 ms |
| Chicago, IL → Indianapolis, IN | 180 | 0 | 254 ms | 246 ms | 8 ms | 1.9 ms | 2.7 ms |

## Tests

`uv run pytest`: 158 offline tests. They cover the brief's rules, the optimizer against brute force, extreme inputs, and chaos tests (garbage input and a failing OSRM; never a 500).

## Assumptions and limits

- The truck **starts with an empty tank** and buys its first fuel at the start, so the total pays for every gallon the trip burns. The price file lists truck stops, not every station, so that fuel is priced at the **nearest listed station**. The response shows which one and how far away it is (`start_fill`).
- Stations sit at their **city centre** (the price file has no coordinates), so detours are estimates, and the map shows each stop downtown rather than at the exit.
- **597 station IDs appear more than once with different prices.** We use the mean. The typical gap between the listings is $0.09, so it rarely changes a plan.
- The plan minimises **fuel cost only**. There is no cost per stop, so it may stop twice close together to buy a few cheaper gallons (Miami → Seattle buys 4 gallons at one stop).
- The price file has only **8 stations in California**, all near the Mexican border. Routes along I-5 (for example Seattle → San Diego) get an error naming the gap.
- The free OSRM server sets the speed of new trips and allows about 1 request per second. In production you'd self-host it (`OSRM_BASE_URL`).

## Built with AI

Built with Claude Code, following the rules in [`CLAUDE.md`](CLAUDE.md) and [`.claude/skills/`](.claude/skills). I reviewed every change.

---

Data: OSRM / © OpenStreetMap contributors · GeoNames (CC BY 4.0) · US Census · Map tiles © Esri. See [data/SOURCES.md](data/SOURCES.md).
