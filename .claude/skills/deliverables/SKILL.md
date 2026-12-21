---
name: deliverables
description: Everything the Spotter reviewer receives for the Fuel Route API assessment - README structure, Postman collection, Docker, CI, git commits, benchmark numbers, the Loom, and the final submission checklist. Use when writing the README, preparing Postman or Docker, committing, or getting ready to submit.
---

# Deliverables: Fuel Route API

The reviewer gets a GitHub link and a Loom link. They will open the README, try to run it, call the API in Postman, and skim the code. Optimise for that path.

## README.md: short, crisp, precise (not an essay)

Hard limits:
- **≤ 150 lines** in total. Each section is a table, a code block or ≤ 3 short bullets.
- No paragraphs longer than 2 sentences. No marketing words. Numbers instead of adjectives.
- Deep detail (proofs, algorithm walkthroughs, data notes) belongs in module docstrings and tests. The README links to them in one line.
- If a section doesn't help the reviewer run, call, or judge the API, cut it.

Sections in this order (run first, explain second):

1. **Title + one paragraph** + a headline result line, e.g. `New York → Los Angeles: 2,794 mi, 6 stops, $812.44, 1 routing call, 610 ms cold / 4 ms cached`.
2. **Quick start**
   ```bash
   uv sync
   uv run manage.py migrate && uv run manage.py load_stations
   uv run manage.py runserver
   ```
   or `docker compose up --build`. Then one `curl` example and "import `postman/` into Postman".
3. **API**: params, an abridged response, the error table, link to `/api/docs/`.
4. **How it works**: a short flow diagram; where the single OSRM call is; stations placed offline.
5. **Why the plan is the cheapest**: the fill-or-just-enough rule in 3 lines, the $170 / $160 / $130 example, the property test.
6. **Data decisions**: cleaning rules and the coverage report numbers.
7. **Assumptions** table.
8. **Performance**: the table from `scripts/benchmark.py` (cold vs cached; our compute vs OSRM time).
9. **Tests**: how to run, what they prove.
10. **Trade-offs and next steps**: public OSRM has no SLA (self-host it), city-level placement (exit-level method checked), live prices, PostGIS for a much bigger catalogue.
11. **How I worked with AI**: 3–4 plain sentences. I used Claude Code, guided by `CLAUDE.md` and the skills in `.claude/skills/`, which set the rules for structure, naming, comments, patterns and tests. I reviewed and own every line. Link both.
12. **Attribution**: OpenStreetMap contributors / OSRM, GeoNames (CC BY 4.0), US Census, Leaflet.

Use the `comments-and-docs` rules: simple English, numbers instead of adjectives.

## Postman (`postman/`)

- `fuel-route-api.postman_collection.json` (v2.1) with a `{{base_url}}` variable, plus `local.postman_environment.json`.
- Requests, in demo order: New York → Los Angeles · the same again (cached) · Chicago → Indianapolis (0 stops) · `Springfield` (ambiguous, 422) · Anchorage (outside coverage, 422) · Toronto (not in the US, 422) · missing `finish` (400).
- Each request has `pm.test` checks: status code; `meta.routing_api_calls` is ≤ 1; every leg ≤ 500 mi; the sum of stop costs equals `total_cost_usd`; problem+json shape on errors.
- The first request has a Visualizer script (`pm.visualizer.set`) that draws the route and stops with Leaflet.

## Docker

- `Dockerfile`: `python:3.14-slim`, uv to install from `uv.lock`, `collectstatic` (whitenoise), non-root user, `gunicorn config.wsgi` with 2 workers.
- `compose.yaml`: `web` + `db` (Postgres 17) + `cache` (Redis 7). The entrypoint runs `migrate` and `load_stations`, then starts gunicorn. Healthchecks on db and cache.

## CI (`.github/workflows/ci.yml`)

On push/PR: `uv sync --locked` → `ruff check` → `ruff format --check` → `mypy routing/engine` → `pytest`. Python 3.12 and 3.14; one job runs on a Postgres service container. Put the badge in the README.

## Git

- Conventional Commits: `feat(optimizer): …`, `fix(api): …`, `test(corridor): …`, `docs(readme): …`, `chore: …`.
- Small commits, each green. Never commit `.env`, `db.sqlite3`, `.cache/` or `docs/`. `CLAUDE.md` and `.claude/skills/` **are** committed (they show the AI workflow).
- **Never add `Co-Authored-By` or any AI attribution lines** to commit messages or PR descriptions, even if a tool suggests it.

## Benchmark (`scripts/benchmark.py`)

Calls the running server: NYC → LA, Chicago → Indianapolis and Dallas → Atlanta, cold (cache cleared) and cached, N=20 for the cached runs. Prints p50/p95 for total time and for the `meta.timings_ms` stages. Paste the table into the README.

## Loom (≤ 5:00, target 4:30)

0:00 what it does + the headline → 0:20 Postman demo (map in Visualize, cached repeat, 0-stop trip, errors, green tests) → 1:40 code (`plan_route` → the OSRM call → corridor → optimizer → trap and property tests) → 3:30 data and assumptions → 4:10 next steps → close. Rehearse twice.

## Final checklist before submitting

- [ ] Every row of the CLAUDE.md section-1 table works
- [ ] Fresh clone in a new folder → README quick start works (uv path and Docker path)
- [ ] CI green; README numbers are real and current
- [ ] Repo public; README, Postman and the Loom link open in a private window
- [ ] Loom ≤ 5:00
- [ ] GitHub + Loom links submitted on the questionnaire page from Ena's mail before 2026-12-23 22:30 IST
