---
name: design-patterns
description: Which design patterns and principles the Fuel Route API assessment repo uses, where, and which are banned. Use when deciding where new code goes, or before adding any class, layer, abstraction or dependency.
---

# Design patterns: only what earns its place

This is a one-endpoint service. Reviewers reward clear structure and mark down over-abstraction. Before adding anything, answer: **"What problem does this remove today?"** If the answer is "flexibility later", don't add it.

## Patterns we use (and where)

| Pattern / principle | Where | What it means here |
|---|---|---|
| Service layer (HackSoft style) | `routing/services.py` | `plan_route()` runs one request: resolve places → fetch the route → find stations → optimise → cache. Views stay thin |
| Selector | `routing/selectors.py` | `get_station_table()` is the only code that reads `FuelStation` for the hot path |
| Value objects | `routing/engine/types.py` | Frozen dataclasses with units in field names; easy to test and safe to cache |
| Pure functional core | `routing/engine/` | No Django, no I/O. Same input → same output |
| Client module (adapter) | `routing/clients/osrm.py`, `nominatim.py` | The only place that knows the external API format. Returns our dataclasses, raises our errors |
| Cache-aside | `services.plan_route` | Look in the cache; on a miss, compute and store. The key includes the dataset version |
| Single responsibility | everywhere | A module changes for one reason (for example, OSRM changes its API → only `osrm.py` changes) |
| Dependency direction | everywhere | `apis` → `services` → `selectors` / `clients` / `engine`. `engine` depends on nothing |
| Atomic import | `load_stations` | One `transaction.atomic()`; rerunning gives the same result (idempotent) |

The SOLID principles show up as the rows above. Don't add interfaces just to "show" them.

## Banned unless the user approves

- Abstract base classes or `Protocol`s with a single implementation
- Dependency-injection frameworks, service containers, registries, plugin systems
- Repository classes wrapping the Django ORM
- Event buses, signals for business logic, Celery or background jobs
- Generic `BaseService` / `BaseManager` / mixin towers
- Custom middleware unless a built-in can't do it
- Strategy objects for choices that have one real option (like the duplicate-price rule: it's a constant)
- New top-level packages, `utils.py`, `helpers.py`

## Testing seams without abstractions

- External HTTP is replaced in tests with `respx` at the `httpx` boundary, not with fake classes.
- Pure engine functions take plain arguments, so tests call them directly.

## When something gets hard

Prefer, in order: a clearer function name → splitting a function → a new function in the same module → a new module in the right folder. A new class or layer comes last, and it needs a one-sentence reason in the commit message.
