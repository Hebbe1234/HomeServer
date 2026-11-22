# HomeServer

Personal data hub: collects data from the apps I use (weather, Todoist,
Google Calendar, ...), stores it with history, and exposes it via a REST API
and an MCP server. Home Assistant shows it on tablets around the home.

Design: [docs/superpowers/specs/2026-11-22-homeserver-design.md](docs/superpowers/specs/2026-11-22-homeserver-design.md)

## Workflow

Trunk-based development. Every change is a short-lived branch merged by pull
request, linked to an issue, written test-first, and gated by CI.

## Run it

Prerequisites: Docker with the Compose plugin.

```sh
cp .env.example .env
```

Edit `.env`:

- `POSTGRES_PASSWORD`: set a real database password.
- `HOMESERVER_HOME_LAT` / `HOMESERVER_HOME_LON`: your home coordinates (used for the weather).
- `HOMESERVER_HOST`: the address the port is published on. The default `127.0.0.1` is
  loopback only. To reach the server from the LAN, set it to the server's LAN IP
  (for example `192.168.1.50`), not `0.0.0.0`, which would expose every interface.
- `HOMESERVER_PORT`: host port (default `8000`).

Start, watch and stop:

```sh
docker compose up -d --build     # build and start (migrations run on app start)
docker compose logs -f app       # follow the app logs
docker compose down              # stop (add -v to also delete the database volume)
```

Run the migrations by hand (normally not needed):

```sh
docker compose run --rm app alembic upgrade head
```

Endpoints (replace `<host>:<port>` with `HOMESERVER_HOST:HOMESERVER_PORT`):

- `GET http://<host>:<port>/health`: liveness and database status.
- `GET http://<host>:<port>/weather/current`: latest stored weather (404 until the first fetch succeeds).
- `http://<host>:<port>/mcp`: MCP server (streamable HTTP).

## MCP

Read-only MCP server with tools `get_weather` and `source_status`. Connect
Claude Code on the LAN, using the host and port from `.env`:

```sh
claude mcp add --transport http homeserver http://<HOMESERVER_HOST>:<HOMESERVER_PORT>/mcp
```

Then ask for the current weather. The server is LAN-only: claude.ai in the
cloud cannot reach it.

## Local development

```sh
uv sync                       # install dependencies
uv run pytest                 # unit tests (integration tests skip without a database)
uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

Run the app against a Postgres you already have:

```sh
export HOMESERVER_DATABASE_URL=postgresql://user:password@localhost:5432/homeserver
export HOMESERVER_HOME_LAT=55.68 HOMESERVER_HOME_LON=12.57
uv run alembic upgrade head
uv run uvicorn --factory homeserver.main:create_app --host 127.0.0.1 --port 8000
```

Integration tests need a Postgres and `HOMESERVER_TEST_DATABASE_URL`. They
drop and recreate the `public` schema, so the database name must contain
`test` and must differ from `HOMESERVER_DATABASE_URL`; otherwise the run aborts.

```sh
export HOMESERVER_TEST_DATABASE_URL=postgresql://user:password@localhost:5432/homeserver_test
uv run pytest
```
