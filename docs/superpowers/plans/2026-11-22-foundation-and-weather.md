# Foundation and Weather Slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested, CI-gated Python service that collects weather from Open-Meteo on a schedule, stores it in Postgres, and serves it over REST and MCP.

**Architecture:** Modular monolith (design approach A). One FastAPI app with a source registry, a scheduler that runs sources and records per-source status, a repository layer over Postgres, REST routes, and an MCP server mounted in the same app on top of the same query layer.

**Tech Stack:** Python 3.12, uv, FastAPI, pydantic-settings, SQLAlchemy 2 + Alembic (psycopg 3), APScheduler, httpx, official `mcp` SDK, pytest, pytest-asyncio, respx, ruff, mypy, Postgres 16, Docker Compose, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-11-22-homeserver-design.md`

**Covers issues:** #2, #3, #4, #5. One branch and one PR per task, each `Closes #n` where the task finishes an issue. Tests first.

## Global Constraints

- Python 3.12; package `homeserver` under `src/homeserver/`; tests under `tests/{unit,integration}/`.
- Record schema: `source`, `kind`, `external_id`, `payload`, `observed_at` (timezone-aware UTC).
- Weather provider: Open-Meteo, no API key. No secrets in the repo; config from env.
- API and MCP are read-only. Every data response carries `as_of` and `stale`.
- LAN only: bind to the configured host, no auth in v1.
- Merge by squash PR only; CI (lint, format check, mypy, tests) must pass before merge. No direct pushes to `master`.

## Review Focus

- Open-Meteo times out or returns 5xx: the error is recorded in source status, old data is still served, `stale` becomes true after the allowed age.
- Open-Meteo returns a payload missing expected fields: the fetch fails loudly (recorded error), nothing partial is stored.
- No weather stored yet (first boot): `/weather/current` returns 404 with a clear body, MCP tool returns an explicit "no data" result; neither crashes.
- Fetching twice for the same observation time does not create duplicates (upsert on `source, kind, external_id`).
- Database unreachable: `/health` returns 503 with `db: down`, not an unhandled 500.

## File Structure

```
pyproject.toml, uv.lock, .gitignore, Dockerfile, compose.yaml, alembic.ini
.github/workflows/ci.yml, .github/dependabot.yml, .github/pull_request_template.md
.github/ISSUE_TEMPLATE/{feature,bug,idea}.md
src/homeserver/main.py             create_app() wiring
src/homeserver/core/config.py      Settings
src/homeserver/core/health.py      /health route
src/homeserver/core/clock.py       Clock protocol + SystemClock
src/homeserver/core/scheduler.py   run_source(), build_scheduler()
src/homeserver/store/db.py         engine/session factory
src/homeserver/store/models.py     RecordRow, SourceStatusRow
src/homeserver/store/repo.py       Repository
src/homeserver/store/migrations/   Alembic env + versions
src/homeserver/sources/base.py     Record, Source protocol, registry
src/homeserver/sources/weather/    client.py (Open-Meteo), source.py
src/homeserver/api/weather.py      GET /weather/current
src/homeserver/queries.py          get_current_weather() shared by REST and MCP
src/homeserver/mcp/server.py       MCP tools
tests/unit/, tests/integration/
```

---

### Task 1: Skeleton, tooling and CI (closes #2)

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/homeserver/__init__.py`, `tests/unit/test_smoke.py`, `.github/workflows/ci.yml`, `.github/dependabot.yml`, `.github/pull_request_template.md`, `.github/ISSUE_TEMPLATE/{feature,bug,idea}.md`

**Interfaces:**
- Produces: `homeserver.__version__: str`; CI jobs `lint`, `typecheck`, `test` that every later PR must pass; `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src` as the standard commands.

- [ ] **Step 1: Write the failing test** in `tests/unit/test_smoke.py`: `test_package_exposes_version` asserts `homeserver.__version__ == "0.1.0"`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_smoke.py -v`. Expected: FAIL (no module).
- [ ] **Step 3: Create the uv project** in `pyproject.toml` (src layout, requires-python `>=3.12`, dev group with pytest, pytest-asyncio, respx, ruff, mypy; ruff and mypy strict config) and define `__version__ = "0.1.0"` in `src/homeserver/__init__.py`.
- [ ] **Step 4: Run** `uv run pytest -v && uv run ruff check . && uv run ruff format --check . && uv run mypy src`. Expected: all pass.
- [ ] **Step 5: Add `.github/workflows/ci.yml`** triggered on `pull_request` and push to `master`, with jobs `lint`, `typecheck`, `test` using `astral-sh/setup-uv`; pin actions by major version. Add Dependabot for `pip` (uv) and `github-actions`, weekly. PR template asks: linked issue, the test that proves the change, how it was verified. Issue templates for feature, bug, idea.
- [ ] **Step 6: Commit, push branch, open PR** `Closes #2`. Expected: the three CI jobs go green on the PR.

### Task 2: Config and /health (part of #3)

**Files:**
- Create: `src/homeserver/core/config.py`, `src/homeserver/core/health.py`, `src/homeserver/core/clock.py`, `src/homeserver/main.py`
- Test: `tests/unit/test_config.py`, `tests/unit/test_health.py`

**Interfaces:**
- Produces: `Settings(BaseSettings)` with `database_url: str`, `home_lat: float`, `home_lon: float`, `weather_interval_minutes: int = 15`, `weather_max_age_minutes: int = 45`, `host: str = "127.0.0.1"`, `port: int = 8000` read from env prefix `HOMESERVER_`; `get_settings() -> Settings`; `Clock` protocol with `now() -> datetime` (aware UTC) and `SystemClock`; `create_app(settings: Settings | None = None) -> FastAPI`.
- `GET /health` returns `{"status": "ok", "db": "up"}` with 200 once Task 3 supplies a DB ping; until then `db` is `"unknown"`.

- [ ] **Step 1: Failing tests:** `test_settings_read_from_env` (env `HOMESERVER_HOME_LAT=55.68` yields `55.68`); `test_settings_require_database_url` (missing raises `ValidationError`); `test_health_returns_ok` via `httpx.AsyncClient` with `ASGITransport(app=create_app(settings))` asserting 200 and `status == "ok"`.
- [ ] **Step 2: Run** `uv run pytest tests/unit -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. `create_app` includes the health router and stores `settings` on `app.state`.
- [ ] **Step 4: Run** the full check command from Task 1. Expected: pass.
- [ ] **Step 5: Commit and PR** (references #3).

### Task 3: Database, migrations, repository, container (closes #3)

**Files:**
- Create: `src/homeserver/store/{db,models,repo}.py`, `src/homeserver/store/migrations/`, `alembic.ini`, `Dockerfile`, `compose.yaml`
- Modify: `.github/workflows/ci.yml` (Postgres 16 service for tests; docker build job), `src/homeserver/core/health.py` (real DB ping)
- Test: `tests/integration/conftest.py`, `tests/integration/test_repo.py`, `tests/integration/test_health_db.py`

**Interfaces:**
- Consumes: `Settings.database_url` (Task 2).
- Produces: `RecordRow(source, kind, external_id, payload: JSONB, observed_at)` unique on `(source, kind, external_id)`; `SourceStatusRow(source PK, last_success: datetime|None, last_error: str|None, last_attempt: datetime|None)`; `Repository` taking a SQLAlchemy `Session` with `upsert_record(r: Record) -> None`, `latest_record(source: str, kind: str) -> Record | None`, `mark_success(source: str, at: datetime) -> None`, `mark_error(source: str, at: datetime, error: str) -> None`, `get_status(source: str) -> SourceStatus | None`, `ping() -> bool`. `Record` is defined in Task 4; to avoid a cycle, define `Record` and `SourceStatus` dataclasses in `homeserver/sources/base.py` as part of this task and Task 4 reuses them.
- Integration fixtures run Alembic `upgrade head` against a fresh schema per test session and roll back per test.

- [ ] **Step 1: Failing tests:** `test_upsert_is_idempotent` (same key twice leaves one row, payload updated); `test_latest_record_returns_newest_observed_at`; `test_mark_error_keeps_last_success`; `test_health_reports_db_down` (point the app at a bad URL, expect 503 and `db == "down"`).
- [ ] **Step 2: Run** `uv run pytest tests/integration -v` against a local Postgres 16. Expected: FAIL.
- [ ] **Step 3: Implement** models, Alembic initial migration, repository (use `INSERT ... ON CONFLICT DO UPDATE` for upsert), and the health DB ping.
- [ ] **Step 4: Add `Dockerfile`** (uv-based, non-root) and `compose.yaml` with `app` and `db` (healthcheck, named volume); add the CI service container and a job that builds the image.
- [ ] **Step 5: Run** all checks plus `docker compose up --build -d` then `curl localhost:8000/health` expects `{"status":"ok","db":"up"}`.
- [ ] **Step 6: Commit and PR** `Closes #3`.

### Task 4: Source contract, runner and scheduler (part of #4)

**Files:**
- Create: `src/homeserver/sources/base.py` (extend), `src/homeserver/core/scheduler.py`
- Test: `tests/unit/test_runner.py`, `tests/integration/test_scheduler.py`

**Interfaces:**
- Consumes: `Repository`, `Clock`, `Settings`.
- Produces: `Source` protocol: `name: str`, `interval_minutes: int`, `async fetch() -> list[Record]`; `SourceRegistry` with `register(source: Source) -> None` and `all() -> list[Source]`; `async run_source(source: Source, repo: Repository, clock: Clock) -> None` (on success upserts all records then `mark_success`; on any exception calls `mark_error` with the message and does not raise); `build_scheduler(registry, session_factory, clock) -> AsyncIOScheduler` adding one interval job per source and running each source once at startup. The app lifespan starts and stops the scheduler.

- [ ] **Step 1: Failing tests** with a fake source: `test_run_source_stores_records_and_marks_success`; `test_run_source_records_error_and_does_not_raise` (fetch raises `RuntimeError("boom")`, status `last_error == "boom"`); `test_failed_run_keeps_previously_stored_records`; `test_partial_failure_stores_nothing` (fetch raises after building records: no rows written); scheduler test asserts one job per registered source.
- [ ] **Step 2: Run** and confirm FAIL.
- [ ] **Step 3: Implement** the signatures. Wrap upserts and `mark_success` in a single transaction.
- [ ] **Step 4: Run** all checks. Expected: pass.
- [ ] **Step 5: Commit and PR** (references #4).

### Task 5: Weather source and GET /weather/current (closes #4)

**Files:**
- Create: `src/homeserver/sources/weather/{client,source}.py`, `src/homeserver/queries.py`, `src/homeserver/api/weather.py`
- Modify: `src/homeserver/main.py` (register `WeatherSource`, include router)
- Test: `tests/unit/test_weather_client.py`, `tests/integration/test_weather_api.py`

**Interfaces:**
- Consumes: `Source`, `Record`, `Repository`, `Clock`, `Settings`.
- Produces: `async fetch_current(client: httpx.AsyncClient, lat: float, lon: float) -> WeatherObservation` (dataclass: `observed_at: datetime` aware UTC, `temperature_c: float`, `wind_kmh: float`, `weather_code: int`) calling `https://api.open-meteo.com/v1/forecast` with `current=temperature_2m,weather_code,wind_speed_10m&timezone=UTC`, raising `WeatherFetchError` on non-2xx, timeout, or missing fields; `WeatherSource(Source)` with `name = "weather"`, producing one `Record(kind="current", external_id=<observed_at ISO>)`; `get_current_weather(repo, settings, clock) -> WeatherResult | None` in `queries.py` returning observation plus `as_of` and `stale` (`stale` when `clock.now() - as_of > weather_max_age_minutes`); `GET /weather/current` returning `{"temperature_c", "wind_kmh", "weather_code", "as_of", "stale"}` or 404 `{"detail": "no weather data yet"}`.

- [ ] **Step 1: Failing tests** using respx: `test_fetch_current_parses_open_meteo_response` (fixture JSON with `current.time == "2026-11-22T10:00"` yields `observed_at == 2026-11-22 10:00 UTC`, correct numbers); `test_fetch_current_raises_on_500`; `test_fetch_current_raises_on_missing_field`; API tests: `test_current_weather_404_when_empty`; `test_current_weather_returns_latest_with_as_of`; `test_current_weather_marked_stale_after_max_age` (fake clock advanced 46 minutes); `test_failed_fetch_still_serves_old_data_and_stale`.
- [ ] **Step 2: Run** and confirm FAIL.
- [ ] **Step 3: Implement** the signatures above; client uses a 10 second timeout.
- [ ] **Step 4: Run** all checks and a manual `curl localhost:8000/weather/current` against compose with real `HOMESERVER_HOME_LAT/LON`. Expected: a real observation.
- [ ] **Step 5: Commit and PR** `Closes #4`.

### Task 6: MCP server with get_weather (closes #5)

**Files:**
- Create: `src/homeserver/mcp/server.py`
- Modify: `src/homeserver/main.py` (mount at `/mcp`)
- Test: `tests/integration/test_mcp.py`

**Interfaces:**
- Consumes: `get_current_weather` from `homeserver.queries` (Task 5).
- Produces: `build_mcp(deps) -> FastMCP` exposing read-only tools `get_weather() -> dict` (same shape as the REST body, or `{"available": false, "reason": "no weather data yet"}`) and `source_status() -> list[dict]` (`source`, `last_success`, `last_error`); streamable HTTP transport mounted at `/mcp`.

- [ ] **Step 1: Failing tests** with the MCP client SDK against the ASGI app: `test_lists_tools` (names include `get_weather`, `source_status`); `test_get_weather_returns_stored_observation`; `test_get_weather_reports_unavailable_when_empty`; `test_source_status_shows_error_after_failed_fetch`.
- [ ] **Step 2: Run** and confirm FAIL.
- [ ] **Step 3: Implement** `build_mcp` reusing the query layer, no duplicated logic.
- [ ] **Step 4: Run** all checks, then connect Claude Code on the LAN with `claude mcp add --transport http homeserver http://<server>:8000/mcp` and ask for the current weather. Expected: a real answer.
- [ ] **Step 5: Document** the connect command in `README.md`. Commit and PR `Closes #5`.

---

## Self-review

- Spec coverage: collectors, history, REST, MCP, as_of/stale, status surface, CI gates, compose stack, secrets-free first source all map to tasks 1–6. Deferred to later plans by design: Home Assistant (#6), Todoist (#7), Calendar (#8), general stale-data surface (#9), deploy (#10), token rotation (#11).
- Type consistency: `Record`, `SourceStatus`, `Repository`, `Clock`, `Settings` names match across tasks; `Record` and `SourceStatus` are created in Task 3 and extended in Task 4, noted in both.
- Review Focus lines each map to a test: timeout/5xx (T5), missing fields (T5, T4 partial failure), empty first boot (T5, T6), idempotency (T3), DB down (T3).
