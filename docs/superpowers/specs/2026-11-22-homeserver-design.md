# HomeServer: design

Status: draft, awaiting approval. Date: 2026-11-22.

## Intent and why

One place that holds the important information from the apps used in daily
life, shown on several screens around the home (tablets running Home
Assistant) and queryable by Claude. Smart-home control will be added later.
The backend, not Home Assistant, is the hub: it owns the data, so history
can be kept, queried, and used from anywhere, including Claude via MCP.

First sources: weather, Todoist, Google Calendar.

## Goals

- Backend service that collects data from pluggable sources on a schedule
  and stores it with history.
- Read API (REST) and an MCP server exposing the same data to Claude.
- Home Assistant shows the data on tablets, fed by the backend.
- Whole stack runs from one `docker compose up` on the home server.
- Professional workflow: trunk-based development, small PRs, GitHub Issues
  as the backlog, TDD, CI that gates every merge.

## Non-goals

- Cloud hosting or access from outside the home network (for now).
- Replacing Home Assistant's device control; HA remains the smart-home layer.
- Multi-user support, accounts, or a public API.
- Writing back to sources (e.g. completing Todoist tasks) in v1.

## Anti-goals (failure even if it "works")

- A source that breaks silently: stale data shown as if fresh.
- Secrets (API tokens, OAuth refresh tokens) committed to the repo.
- A merge to `master` that skipped CI.
- Adding a source requires touching core code beyond registering a module.

## Constraints

- Runs only on the local network on a home server (hardware: to confirm
  at deploy time; assume x86 or arm64 Linux with Docker).
- Because it is LAN-only, claude.ai in the cloud cannot reach the MCP
  server; Claude Code / Claude Desktop on the LAN can. A tunnel
  (e.g. Tailscale) may be added later without redesign.
- Single user, private data: no authentication on the LAN API in v1, but
  bind to the LAN interface only and keep tokens in env/secret files.

## Approaches considered

- **A. Modular monolith (chosen).** One Python service: collectors, REST
  API and MCP server in one process, plus Postgres and Home Assistant in
  Docker Compose. Simplest to test and deploy; boundaries kept by package
  structure. Chosen by the owner.
- B. Separate services per concern. Independent scaling and isolation not
  needed at this size; much more CI and integration overhead.
- C. MQTT event bus. Best fit for future smart-home devices but adds a
  broker and complexity before the first widget exists. Can be added later
  as one more output of the monolith.

## Design

### Stack (my calls; owner may overrule)

- Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, httpx, APScheduler.
- Official MCP Python SDK for the MCP server (streamable HTTP transport).
- Postgres 16. Home Assistant (container) alongside.
- Tooling: uv, ruff, mypy, pytest (+ pytest-asyncio, respx for HTTP mocks,
  testcontainers or a compose Postgres for DB tests).
- Docker Compose for local dev and production.

### Structure

```
src/homeserver/
  core/        config, db, scheduler, clock, health
  sources/     one package per source: weather/, todoist/, gcal/
  api/         REST routes (read-only in v1)
  mcp/         MCP tools mapped onto the same query layer
  store/       models, repositories, migrations
tests/         unit/ (pure), integration/ (db, http mocks), e2e/ (compose)
docs/          specs, plans, runbooks
```

### Source contract

Each source implements a small interface: `name`, `schedule`,
`fetch() -> list[Record]`, and a normalised record schema
(`source`, `kind`, `external_id`, `payload`, `observed_at`). The core
registers sources, schedules them, stores results, and records per-source
status (`last_success`, `last_error`). Adding a source = new package +
registration + tests.

### Freshness and failure

Every source tracks last successful sync. API/MCP responses include
`as_of` and a `stale` flag when a source is past its allowed age. Source
failures are logged and surfaced via `/health` and status data, never
swallowed.

### Interfaces

- REST: `GET /weather/current`, `/tasks`, `/events`, `/health`,
  `/sources` (status).
- MCP tools mirror these (e.g. `get_weather`, `list_tasks`,
  `list_events`, `source_status`), read-only.
- Home Assistant reads the REST API (REST/RESTful sensors or a custom
  integration later); dashboards are stored in the repo as YAML.

### Secrets and auth to sources

- Weather: a keyless provider first (Open-Meteo) to avoid secrets in the
  first slice.
- Todoist: personal API token via env/secret file.
- Google Calendar: OAuth with a stored refresh token; the one-time consent
  flow is its own issue. Read-only scope.

## Engineering workflow

- Trunk-based: `master` is always releasable; short-lived branches
  (`feat/…`, `fix/…`, `docs/…`) merged by PR, ideally under a day each.
- Branch protection on `master`: PR required, required status checks,
  branch up to date, no force-push, no direct push (admin included).
  Squash merge, linear history.
- Issues are the backlog and idea log: labels (`feature`, `bug`, `idea`,
  `chore`, `source`), a simple GitHub Project board, every PR links an
  issue (`Closes #n`). Issue/PR templates in the repo.
- TDD: failing test first, then code; PR template asks for the test that
  proves the change.
- CI (GitHub Actions) on every PR and on `master`: ruff lint + format
  check, mypy, pytest with coverage report (threshold set once there is
  code), Alembic migration check, Docker image build, compose smoke test.
  Dependabot for dependencies and actions.
- Deploy: out of scope for the first slice; later, tagged releases build an
  image pulled by the home server (own issue).

## Delivery order (becomes the first issues)

0. Bootstrap: initial commit of this doc + README to `master`
   (unavoidable direct push on an empty repo), then enable branch
   protection.
1. Project skeleton, tooling, CI, with one trivial passing test.
2. Core: config, DB, migrations, scheduler, `/health`.
3. Source contract + weather source (Open-Meteo) + `/weather/current`.
4. MCP server with `get_weather`.
5. Home Assistant in compose with a weather tile on a dashboard.
6. Todoist source, then Google Calendar source (incl. OAuth flow).
7. Stale-data handling, source status surface.
8. Deploy runbook for the home server.

## Left to the builder

Exact schema/column types, scheduler intervals, API response shapes,
coverage threshold, test container strategy, HA integration method
(RESTful sensors vs. custom integration), dashboard layout.

## Open items

- Home server hardware/OS to confirm before the deploy issue.
- Replace the broad GitHub token with a fine-grained one scoped to this
  repo; delete the plain-text token file from the server.
