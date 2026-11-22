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

## Deploy to the home server

Every merge to `master` that passes CI is deployed automatically by a self-hosted
GitHub Actions runner on the home server (`Deploy` workflow). The runner runs
`deploy/deploy.sh <sha>` as the unprivileged user `homeserver-runner`.

Prerequisites: Debian/Ubuntu server, Docker with the Compose plugin, `git`, `curl`,
`tar`, `openssl`, `openssh-client` and root access.

### One-time setup

1. **Registration token.** In the repo go to Settings -> Actions -> Runners -> New
   self-hosted runner and copy only the token (the value after `--token`). It expires
   after about an hour, so do this right before step 3.
2. **Get the script onto the server** (once), for example on a machine that can read the repo:
   `scp deploy/bootstrap.sh server:` or `git clone` the repo to a scratch directory
   (`git clone git@github.com:Hebbe1234/HomeServer.git`). The script clones the
   repo itself to `/opt/homeserver`.
3. **Run it:** `sudo bash bootstrap.sh`. It prompts for the token without echoing it.
   (`RUNNER_TOKEN` exists for automation or a root shell only: `sudo` resets the environment,
   so exporting it before `sudo` does not work.)
4. **Deploy key.** The repo is private, so the first run generates an ed25519 key for
   `homeserver-runner`, prints the public key and stops if the clone fails. Add that
   public key under repo Settings -> Deploy keys (read-only), then run the script again;
   it continues where it stopped.

What the bootstrap does (safe to re-run; it never overwrites `.env` and does not
re-register a configured runner):

- creates the `homeserver-runner` system user and adds it to the `docker` group;
- clones the repo to `/opt/homeserver` (or `git fetch` if present);
- creates `.env` from `.env.example` only if missing (mode 0600, random database password);
- installs the pinned runner release (sha256 verified), registers it with the label
  `homeserver` and installs it as a systemd service;
- creates `/opt/homeserver-backups` and enables `homeserver-backup.timer` (nightly dump).

Overrides: `DEPLOY_DIR`, `BACKUP_DIR`, `RUNNER_USER`, `REPO_URL`, `RUNNER_URL`, `RUNNER_DIR`,
`DRY_RUN=1` (print actions only). The installed backup units assume the default paths and user.

### Fill in `.env`

Edit `/opt/homeserver/.env`: set `HOMESERVER_HOME_LAT` / `HOMESERVER_HOME_LON` and
`HOMESERVER_HOST` (the server's LAN IP). Leave `POSTGRES_PASSWORD` as generated.

### First deploy, manual deploy, rollback

The first deploy happens on the next merge to `master` (a Deploy job may already be queued
waiting for the new runner). To deploy by hand:

```sh
sudo -u homeserver-runner bash /opt/homeserver/deploy/deploy.sh <commit-sha>
```

`deploy.sh` checks out the commit, rebuilds, and waits for `/health`. If the new version never
becomes healthy it checks out the previous commit and redeploys it, and the job fails. To roll
back by hand, run the same command with the older commit's sha. The database volume and `.env`
are never touched.

### Restore a backup

Backups are `/opt/homeserver-backups/homeserver-<timestamp>.sql.gz` (last 14 kept). Stop the app
so nothing writes while restoring, load the dump into the running database, start the app.
`.env` is mode 0600 owned by `homeserver-runner`, so run every `docker compose` command on the
server as that user (or root):

```sh
cd /opt/homeserver
sudo -u homeserver-runner docker compose stop app
sudo bash -c "gunzip -c /opt/homeserver-backups/<file>" | sudo -u homeserver-runner docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
sudo -u homeserver-runner docker compose start app
```

The dump has no `DROP` statements, so restore into an empty database. For a full reset use
`sudo -u homeserver-runner docker compose down -v`, then `sudo -u homeserver-runner docker compose up -d db`, wait until it
is healthy, and run the restore. WARNING: `down -v` deletes the database volume and all stored
data; take a fresh dump first (`sudo systemctl start homeserver-backup.service`) and keep a copy.

### Runner maintenance

- Logs: `journalctl -u 'actions.runner.*'`; backups: `journalctl -u homeserver-backup`.
- Update the runner: it self-updates by default. To move to a new pinned version, remove the
  runner (below), bump `RUNNER_VERSION` and the two hashes in `deploy/bootstrap.sh`, and re-run it.
- Remove it (the home directory may be 0750, so `cd` inside a root shell):
  `sudo bash -c 'cd /home/homeserver-runner/actions-runner && ./svc.sh stop && ./svc.sh uninstall'`,
  then `sudo -u homeserver-runner bash -c 'cd /home/homeserver-runner/actions-runner && ./config.sh remove --token <removal token>'`
  (token from the runner's page in repo Settings).

### Known limits

- If the workflow times out mid-deploy, rollback is skipped; check the server by hand.
- Changes to `deploy.sh` itself take effect one deploy later (the running deploy used the old copy).
- An older `master` commit can currently be re-deployed by re-running its workflow (issue #59).
- A failing backup is visible only in the journal (`journalctl -u homeserver-backup`).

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
