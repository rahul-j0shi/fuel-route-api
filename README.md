# Fuel Route API

[![CI](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml/badge.svg)](https://github.com/rahul-j0shi/fuel-route-api/actions/workflows/ci.yml)

Give it a start and a finish in the USA. It gives you the route, a map, the **cheapest places to buy fuel**, and the **total fuel cost**.

> **Example: New York → Los Angeles.** 2,794 miles, 9 fuel stops, $864.37 in total, 1 routing call.

## Run it

```bash
uv sync
uv run manage.py migrate
uv run manage.py load_stations
uv run manage.py runserver
```

- **Without `uv`** (Python 3.12 or newer): run `pip install -r requirements.txt`, then the same commands with `python` in place of `uv run`.
- **With Docker:** `docker compose up --build`

## Try it

- **Map:** http://localhost:8000/map?start=New%20York,%20NY&finish=Los%20Angeles,%20CA
- **API:** http://localhost:8000/api/v1/route?start=New%20York,%20NY&finish=Los%20Angeles,%20CA
- **API docs:** http://localhost:8000/api/docs/
- **Postman:** import the `postman/` folder. The **Visualize** tab shows the map.

You can write a place as `Dallas, TX`, `Dallas TX` or `32.78,-96.80`. A big city also works alone: `Chicago`.

## What you get back

A shorter version of the real answer:

```json
{
  "route": { "distance_miles": 2793.9, "map_url": "..." },
  "start_fill": { "gallons_purchased": 6.635, "price_per_gallon_usd": 3.239, "cost_usd": 21.49 },
  "fuel_stops": [
    {
      "sequence": 1,
      "station": { "name": "ACI TRUCK STOP", "city": "Columbia", "state": "NJ" },
      "route_mile": 66.0,
      "gallons_purchased": 33.61,
      "price_per_gallon_usd": 3.079,
      "cost_usd": 103.48
    }
  ],
  "summary": { "total_cost_usd": 864.37, "number_of_stops": 9 },
  "meta": { "routing_api_calls": 1, "cached": false }
}
```

- `start_fill` is the fuel bought before leaving.
- `fuel_stops` are the stops on the way, in order.
- `total_cost_usd` is the start fill plus every stop.

## How it meets the brief

| The brief asks for | What this does |
|---|---|
| Start and finish in the USA | Checks both, and explains the problem if a place does not work |
| A map of the route | A map page, and the route line in the answer |
| Cheapest fuel stops | Finds the lowest total cost, including the extra miles to reach each station |
| 500-mile range, 10 mpg | Never drives more than 500 miles between fuel stops |
| Total fuel cost | Pays for every gallon the trip uses |
| Prices from the file | Uses only that file: 6,626 US stations |
| A free routing API | OSRM, no key needed |
| Few routing calls | **1** for a new trip, **0** for a repeated one |
| Latest stable Django | Django 6.1.4 |
| Fast | See [Speed](#speed) |

## How it works

1. **Find the places** in a list stored in this repo.
2. **Get the route** with one call to OSRM.
3. **Find the stations** within 10 miles of the route.
4. **Pick the cheapest plan.** At each stop the truck either fills up, or buys just enough to reach the next stop. [Research](https://www.cs.umd.edu/projects/gas/) shows that a cheapest plan can always be built this way.
5. **Save the answer**, so the same trip is instant next time.

**Example: Dallas → Houston.** Fuel is $2.864 in Dallas and $2.756 at mile 17. So the truck buys 1.8 gallons in Dallas and the rest at mile 17. It pays $66.59 instead of $68.74.

## Speed

| Route | Miles | New trip | Our code only | Same trip again |
|---|---|---|---|---|
| New York → Los Angeles | 2,794 | 1,700 ms | 102 ms | 2.8 ms |
| Miami → Seattle | 3,303 | 772 ms | 78 ms | 2.7 ms |
| Dallas → Atlanta | 786 | 436 ms | 31 ms | 2.2 ms |
| Chicago → Indianapolis | 180 | 262 ms | 12 ms | 2.1 ms |

For a new trip, 90–95% of the time is spent waiting for the free OSRM server. Measure it yourself: `uv run python scripts/benchmark.py`

## Assumptions and limits

**Fuel**
- The truck **starts empty** and buys its first fuel at the start, at the price of the nearest station in the file. That station can be far away (about 120 miles for Los Angeles), so the answer shows the distance.
- It uses the **full 500 miles** and keeps no reserve, so it can arrive with an empty tank.
- Only **fuel cost** counts. A stop has no cost of its own, so the plan may add a short stop to save a little.

**Price file**
- It has no map positions, so each station is placed at its **town centre**. Distances to stations are estimates.
- **487 stations are listed with more than one price**, and the file does not say which is current. We use the average.
- It has only **8 stations in California**, all in the far south. Long trips through the state, such as Seattle → San Diego, return an error that shows the gap.
- It has no stations in **Alaska or Hawaii**, so those states are not supported.

**Routes**
- OSRM gives **car routes**. Truck height and weight limits are not checked.
- A route may **cross Canada**, for example Detroit → Buffalo.
- The free OSRM server allows about 1 request per second. For real use, run your own and set `OSRM_BASE_URL`.

## Errors

Every error says what went wrong in plain English.

| Status | Error | Meaning |
|---|---|---|
| 400 | <a id="errors-invalid-query"></a>`invalid-query` | A place is missing or not valid, or both places are the same |
| 422 | <a id="errors-place-not-found"></a>`place-not-found` | We do not know this place |
| 422 | <a id="errors-ambiguous-place"></a>`ambiguous-place` | Add a state: there is more than one `Springfield` |
| 422 | <a id="errors-outside-coverage"></a>`outside-coverage` | The place is outside the USA, or in Alaska or Hawaii |
| 422 | <a id="errors-no-route"></a>`no-route` | No road joins the two places |
| 422 | <a id="errors-infeasible-route"></a>`infeasible-route` | Part of the route has no station within 500 miles |
| 502 | <a id="errors-routing-upstream-error"></a>`routing-upstream-error` | OSRM failed |
| 503 | <a id="errors-routing-rate-limited"></a>`routing-rate-limited` | OSRM is busy |
| 503 | <a id="errors-station-data-missing"></a>`station-data-missing` | Run `load_stations` first |
| 504 | <a id="errors-routing-timeout"></a>`routing-timeout` | OSRM took too long |
| 500 | <a id="errors-internal-error"></a>`internal-error` | A bug on our side |

## Tests

`uv run pytest` runs 231 tests and needs no internet. They check the brief's rules, compare the plan with a brute-force answer, and try bad input and a failing OSRM.

## Built with AI

Built with Claude Code, using the rules in [`CLAUDE.md`](CLAUDE.md) and [`.claude/skills/`](.claude/skills). I reviewed every change.

---

Data: OSRM / © OpenStreetMap contributors · GeoNames (CC BY 4.0) · US Census · Map tiles © Esri. See [data/SOURCES.md](data/SOURCES.md).
