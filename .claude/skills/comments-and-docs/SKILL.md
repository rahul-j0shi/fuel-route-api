---
name: comments-and-docs
description: Rules for comments, docstrings, error messages, log lines and README text in the Fuel Route API assessment repo. Use when writing any human-readable text in code or docs. Everything is in simple, easy English.
---

# Comments and docs: simple English

Write for a smart reader whose first language may not be English. Short sentences. Common words. One idea per sentence.

## The rules

1. **Simple English.** Prefer "use" to "utilise", "start" to "initialise", "so" to "therefore". Define any domain term the first time it appears (for example, "route mile: distance from the start, measured along the route").
2. **Explain why, not what.** The code already says what it does.
   - Good: `# OSRM's road distance is the truth; our haversine sum is about 0.2% short, so we scale to it.`
   - Bad: `# multiply by factor`
3. **Short.** Usually one line, at most three. If it needs a paragraph, it belongs in the docstring or the README.
4. **No noise.** No commented-out code, no TODOs, no ASCII art, no emojis, no "added by", no restating the function name.
5. **Keep it true.** If you change code, update or delete its comment in the same commit.
6. **Units are always written:** "miles", "gallons", "USD", "seconds".

## Module docstrings

Every module in `routing/` and `stations/` starts with 1–4 lines: what it owns, and any rule it keeps.

```python
"""Find fuel stations near a route.

Each station gets a route mile (how far along the route it is) and a detour (extra miles to
reach it and come back). Pure Python: no Django imports.
"""
```

## Function docstrings (Google style; include only the sections you need)

```python
def optimize_fuel_stops(stations: list[CorridorStation], route_miles: float) -> FuelPlan:
    """Return the cheapest set of fuel stops for the route.

    At each stop the truck either fills the tank or buys just enough to reach the next stop.
    Khuller, Malekian and Mestre (2007) prove some cheapest plan always has this shape, so
    searching only these choices still finds the true minimum.

    Raises:
        InfeasibleRouteError: If some stretch of road has no station within range.
    """
```

- First line: one sentence, starting with a verb ("Return…", "Load…", "Find…").
- Add `Args:` only when a name plus its type is not enough (units, allowed range).
- Add `Raises:` for every domain error the function can raise.
- Private one-line helpers need no docstring if the name says it all.

## Error messages (API `detail` fields)

Tell the user what happened and what to do, in one or two plain sentences, with numbers.

- Good: `"The price file lists no fuel station near the route between mile 1240 and mile 1790, and a full tank lasts only 500 miles."`
- Good: `"'Springfield' matches several places. Add a state, for example 'Springfield, IL'."`
- Bad: `"Optimization failed: infeasible state space."`

## Log lines

One line per request at INFO: `route_plan start='New York, NY' finish='Los Angeles, CA' cached=false routing_calls=1 total_ms=612`. Use key=value pairs, no prose.

## README

Same rules. Headings a reviewer can scan; commands they can copy; numbers instead of adjectives ("612 ms", not "very fast"). State limits honestly.
