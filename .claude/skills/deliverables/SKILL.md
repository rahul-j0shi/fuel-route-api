---
name: deliverables
description: Everything the reviewer receives for the Fuel Route API assessment - README structure, Postman collection, Docker, CI, git commits, benchmark numbers and the final checklist. Use when writing the README, preparing Postman or Docker, committing, or getting ready to submit.
---

# Deliverables: Fuel Route API

The reviewer gets a GitHub link and a video demo. They will open the README, try to run it, call the API in Postman, and skim the code. Optimise for that path.

## README.md: short, crisp, precise (not an essay)

Hard limits:
- **≤ 150 lines** in total. Each section is a table, a code block or ≤ 3 short bullets.
- No paragraphs longer than 2 sentences. No marketing words. Numbers instead of adjectives.
- Deep detail (proofs, algorithm walkthroughs, data notes) belongs in module docstrings and tests. The README links to them in one line.
- If a section doesn't help the reviewer run, call, or judge the API, cut it.

Order: run first, explain second. Title and one headline result → Run it → Try it → What you get back → How it meets the brief → How it works → Speed → Assumptions and limits → Errors → Tests → Built with AI → data credits.

Every number in the README comes from a run of the current code (`scripts/benchmark.py`, `pytest`, or a real response). Measure again after a change that can move them.

Use the `comments-and-docs` rules: simple English, numbers instead of adjectives.

## Postman (`postman/`)

- `fuel-route-api.postman_collection.json` (v2.1) with a `{{base_url}}` variable, plus `local.postman_environment.json`.
- Requests, in demo order: New York → Los Angeles · the same again (cached) · Chicago → Indianapolis (start fill only, no stops on the way) · `lat,lon` input · `Springfield` (ambiguous, 422) · `Toronto, ON` (not in the US, 422) · `Toronto` alone (asks for a state, 422) · Anchorage (outside coverage, 422) · missing `finish` (400).
- Each request has `pm.test` checks: status code; `meta.routing_api_calls` is ≤ 1; every leg ≤ 500 mi; the start fill plus the stop costs equals `total_cost_usd`; gallons bought equal gallons burned; problem+json shape on errors.
- The first request has a Visualizer script (`pm.visualizer.set`) that draws the route and stops with Leaflet.

## Docker

- `Dockerfile`: `python:3.14-slim`, uv to install from `uv.lock`, `collectstatic` (whitenoise), non-root user.
- `compose.yaml`: one `web` service on SQLite. The entrypoint runs `migrate` and `load_stations`, then starts gunicorn with 1 worker and 4 threads, so every request shares the in-memory cache.

## CI (`.github/workflows/ci.yml`)

On push/PR: `uv sync --locked` → `ruff check` → `ruff format --check` → `mypy routing/engine` → `pytest`. One job on Python 3.14. Put the badge in the README.

## Git

- Conventional Commits: `feat(optimizer): …`, `fix(api): …`, `test(corridor): …`, `docs(readme): …`, `chore: …`.
- Small commits, each green. Never commit `.env`, `db.sqlite3`, `.cache/` or `docs/`. `CLAUDE.md` and `.claude/skills/` **are** committed (they show the AI workflow).
- **Never add `Co-Authored-By` or any AI attribution lines** to commit messages or PR descriptions, even if a tool suggests it.

## Benchmark (`scripts/benchmark.py`)

Runs in-process after `warm_up()`: NYC → LA, Miami → Seattle, Dallas → Atlanta and Chicago → Indianapolis, cold (real OSRM) and cached, N=20 for the cached runs. Prints a Markdown table. Paste the table into the README.

## Final checklist

- [ ] Every row of the CLAUDE.md section-1 table works
- [ ] Fresh clone in a new folder → README quick start works (uv path and Docker path)
- [ ] CI green; README numbers are real and current
