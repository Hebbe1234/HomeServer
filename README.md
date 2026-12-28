# HomeServer

Personal data hub: collects data from the apps I use (weather, Todoist,
Google Calendar, ...), stores it with history, and exposes it via a REST API
and an MCP server. A web page of our own for the tablets around the home is planned (issue #155).

Design: [docs/superpowers/specs/2026-11-22-homeserver-design.md](docs/superpowers/specs/2026-11-22-homeserver-design.md)

## Workflow

Trunk-based development. Every change is a short-lived branch merged by pull
request, linked to an issue, written test-first, and gated by CI checks that are run locally
(only the ones a change can affect). The GitHub Actions workflows are manual-only.

## Run it

Prerequisites: Docker with the Compose plugin.

```sh
cp .env.example .env
```

Edit `.env`:

- `POSTGRES_PASSWORD`: set a real database password.
- `HOMESERVER_HOME_LAT` / `HOMESERVER_HOME_LON`: your home coordinates (used for the weather).
- `HOMESERVER_TIMEZONE` (optional): IANA time zone that decides where a day starts and ends in
  `GET /today` (default `Europe/Copenhagen`).
- `HOMESERVER_TRIAGE_TIME` (optional): local time `HH:MM` (default `16:30`; a bad value falls back to it) from which
  the Day screen opens the evening triage card by itself, once a day, while overdue tasks remain; the "Triage (N)"
  link opens it any time. `GET /tasks/triage` carries `trigger_time` and `tomorrow_first` (first timed event
  tomorrow, for the "Shut down" card); the weekly review has a `triage_line` ("triaged 14 tasks, 3 buried").
- `HOMESERVER_PRESENCE_DEVICE_MACS` (optional): comma separated MACs of the owner's phone(s). Home while any
  is on the Wi-Fi; `GET /presence/streak` (and MCP `get_indoor_streak`) gives days since the last time out
  for 30+ minutes (gaps under 20 minutes ignored). Blank: status `unknown`.
- `HOMESERVER_TODOIST_HIDDEN_LABEL` (optional): Todoist tasks with this label are left out of `GET /today`
  and the screens (default `gemt`; blank hides nothing). `GET /tasks` still lists them, with their labels.
- `HOMESERVER_TODOIST_WAITING_LABEL` (optional): label that `POST /tasks/{id}/stop` with `wait` adds (default `venter`);
  the task is hidden like `gemt` too.
- `HOMESERVER_PENCIL_LABEL_DURATIONS` (optional): default task length in minutes per Todoist label, for example
  `quick=15,admin=30`. Applies to tasks without a Todoist duration of their own (the first matching label wins;
  day durations are ignored). Blank: no defaults. A malformed value stops startup.
- `HOMESERVER_HOST`: the address the port is published on. The default `127.0.0.1` is
  loopback only. To reach the server from the LAN, set it to the server's LAN IP
  (for example `192.168.1.50`), not `0.0.0.0`, which would expose every interface.
- `HOMESERVER_PORT`: host port (default `8000`).
- `HOMESERVER_ALLOWED_HOSTS` (optional): extra Host header names, comma separated (for example
  `homeserver.lan`). Loopback and `HOMESERVER_HOST` are always accepted; requests with any other
  `Host` get a 400 (protection against DNS rebinding).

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
- `GET http://<host>:<port>/tasks`, `/events`, `/today`: stored Todoist tasks, calendar events and the merged day.
- `GET http://<host>:<port>/library`: stored library loans and reservations (404 until the first fetch succeeds, see [Library](#library)).
- `POST http://<host>:<port>/tasks/<id>/complete`: completes a Todoist task (the hub's only write, see below).
- `http://<host>:<port>/mcp`: MCP server (streamable HTTP).

**The one write.** `POST /tasks/<id>/complete` closes the task in Todoist (a recurring task advances to
its next date) and removes it from the stored list at once. It takes no body, only acts on a task id the
hub already holds (404 otherwise, which is also the answer to a second tap), needs `HOMESERVER_TODOIST_TOKEN`
(503 without it) and answers 502 if Todoist fails; the token never leaves the server. There is no login:
anyone who can reach the app on your network can complete tasks, so keep it LAN-only and set
`HOMESERVER_HOST` and `HOMESERVER_ALLOWED_HOSTS` to the addresses you really use.

## Library

Shows your loans and reservations at Aalborg Bibliotekerne: what is due and when, what is overdue and
which reservations are ready for pickup. The hub logs in to the library website with your library card
and PIN about every six hours and stores a snapshot (the website client reads the same pages as your browser).

Set these in `.env` only (never in code, logs or the database; the source stays off while either is empty):

- `HOMESERVER_LIBRARY_CARD`: the library card number (a CPR number also works).
- `HOMESERVER_LIBRARY_PIN`: the PIN.
- `HOMESERVER_LIBRARY_INTERVAL_MINUTES` (default `360`) and `HOMESERVER_LIBRARY_MAX_AGE_MINUTES`
  (default `1440`, after which the data is flagged `stale`).

If the library rejects the login the source stops trying until you fix the credentials, so the card
is not locked by repeated attempts.

`GET /library` (and the MCP tool `get_library`, same content) answers 404 `no library data yet` before
the first fetch, otherwise:

```json
{
  "loans": [{"id": "l1", "title": "...", "due": "2026-11-30", "overdue": false}],
  "reservations": [{"id": "r1", "title": "...", "state": "ready", "pickup_by": "2026-11-28"}],
  "next_due": "2026-11-30", "overdue_count": 0, "ready_count": 1, "reservations_total": 1,
  "as_of": "2026-11-22T10:00:00Z", "stale": false
}
```

Loans are sorted soonest due first; a loan is overdue when it was due before today (in
`HOMESERVER_TIMEZONE`). `state` is `ready` when a reservation can be picked up, otherwise `waiting`.

The Library page has a Renew button on each renewable loan (`POST /library/loans/{id}/renew`). One
tap makes one login and one renewal request; it is never retried. Guest mode cannot renew.

## Deploy to the home server

Deploys are manual: nothing is deployed automatically. On the home server run
`sudo -u homeserver-runner bash /opt/homeserver/deploy/deploy.sh <sha>` (a commit on `master`).
The `Deploy` workflow can still be started by hand from the Actions tab, but the runner hook
below only allows the `workflow_run` event, so update the hook first if you want that. Treat that user as root-equivalent:
it is in the `docker` group, which can control the whole machine.

Prerequisites: Debian/Ubuntu server, Docker Engine with the Compose plugin installed with apt
from docs.docker.com (the snap package is refused), `git`, `curl`,
`tar`, `openssl`, `openssh-client` and root access.

### One-time setup

1. **Cancel queued deploys.** In the repo's Actions tab, cancel any queued or pending
   `Deploy` runs first (or accept that the first one deploys right away). A runner picks
   up waiting jobs the moment it starts. Queued runs older than 24h fail on their own (red
   runs and failure emails), which is harmless.
2. **Get the script onto the server** (once), for example on a machine that can read the repo:
   `scp deploy/bootstrap.sh server:` or `git clone` the repo to a scratch directory
   (`git clone git@github.com:Hebbe1234/HomeServer.git`). The script clones the
   repo itself to `/opt/homeserver`.
3. **Run it:** `sudo bash bootstrap.sh`. The first run stops after printing the deploy
   key (step 4); no token is needed yet.
4. **Deploy key.** The repo is private, so the first run generates an ed25519 key for
   `homeserver-runner`, prints the public key and stops if the clone fails. Add that
   public key under repo Settings -> Deploy keys (read-only).
5. **Registration token, then run it again.** Right before the second run, go to Settings ->
   Actions -> Runners -> New self-hosted runner and copy only the token (the value after
   `--token`); it expires after about an hour. Run `sudo bash bootstrap.sh` again: it creates
   `.env`, then pauses and asks you to edit it (see below) before it installs the runner, and
   prompts for the token without echoing it. (`RUNNER_TOKEN` exists for automation or a root
   shell only: `sudo` resets the environment, so exporting it before `sudo` does not work.)

What the bootstrap does (safe to re-run; it never overwrites `.env` and does not
re-register a configured runner):

- creates the `homeserver-runner` system user and adds it to the `docker` group;
- clones the repo to `/opt/homeserver` (or `git fetch` if present);
- creates `.env` from `.env.example` only if missing (mode 0600, random database password) and
  pauses so you can fill it in before the runner starts;
- installs the pinned runner release (sha256 verified), registers it with the label
  `homeserver` and installs it as a systemd service;
- creates `/opt/homeserver-backups` and enables `homeserver-backup.timer` (nightly Postgres dump).

Overrides: `DEPLOY_DIR`, `BACKUP_DIR`, `RUNNER_USER`, `REPO_URL`, `RUNNER_URL`, `RUNNER_DIR`,
`DRY_RUN=1` (print actions only), `BOOTSTRAP_ASSUME_YES=1` (do not wait for Enter at the `.env`
pause; prints a warning and continues, so a queued deploy may use placeholder values). The installed backup units assume the default paths and user.

### Fill in `.env`

Edit `/opt/homeserver/.env` while bootstrap is paused (before the runner is installed): set
`HOMESERVER_HOME_LAT` / `HOMESERVER_HOME_LON` and `HOMESERVER_HOST` (the server's LAN IP).
Leave `POSTGRES_PASSWORD` as generated. If bootstrap is not run from a terminal it cannot wait
and prints a warning instead.

Compose reads `.env` only when the stack is brought up, so to apply later `.env` changes run:

```sh
cd /opt/homeserver && sudo -u homeserver-runner docker compose up -d
```

`HOMESERVER_HOST` is a fixed LAN IP, so give the server a DHCP reservation on your router.
After a reboot, check that the app came back (`curl http://<host>:<port>/health`).

Run manual deploys and every `docker compose` command as `sudo -u homeserver-runner`, never
as root: git refuses the checkout ("dubious ownership") and files get the wrong owner.

### Secrets in `.env`

Add or change a secret on the server without it showing up anywhere (hidden prompt, never an
argument, never printed, so not in shell history or `ps`):

```
sudo bash /opt/homeserver/deploy/set-secret.sh HOMESERVER_TODOIST_TOKEN
sudo bash /opt/homeserver/deploy/set-secret.sh --no-apply HOMESERVER_GOOGLE_CLIENT_ID HOMESERVER_GOOGLE_CLIENT_SECRET
sudo bash /opt/homeserver/deploy/set-secret.sh --list     # which variables are set, never their values
sudo bash /opt/homeserver/deploy/set-secret.sh --unset HOMESERVER_STORYGRAPH_EMAIL   # remove a variable
```

It replaces an existing assignment (no duplicates), keeps other lines and the file's owner and
mode, and then runs `docker compose up -d` so the app picks the change up (pass `--no-apply` to only edit
the file). Values with a
single quote are refused.

### First deploy, manual deploy, rollback

The first deploy happens on the next merge to `master` (a Deploy job may already be queued
waiting for the new runner; see step 1). To deploy by hand:

```sh
sudo -u homeserver-runner bash /opt/homeserver/deploy/deploy.sh <commit-sha>
```

`deploy.sh` first runs `deploy/backup.sh` (a failed backup aborts the deploy before anything changes; the
database container must be running, so on the very first deploy create the stack once by hand), then checks out the commit, rebuilds, and waits for `/health`. If the new version never
becomes healthy it checks out the previous commit and redeploys it, and the job fails. To roll
back by hand, run the same command with the older commit's sha. Set `DEPLOY_PULL=1` to also refresh base
images (`docker compose build --pull`) for that deploy. The database volume and `.env`
are never touched.

If the full stack does not start (an unhealthy VPN container, say), the script starts the app and
database on their own, then the other services one by one, and warns with the names of those that are
not started (after one retry). Such a deploy counts as failed and rolls back; the hub stays up
while it does.

Rollback restores the CODE, not the SCHEMA. The app runs `alembic upgrade head` on start, so if
the new version applied a migration before failing its health check, the old code meets a
newer database schema and keeps crashing; `deploy.sh` then prints `ROLLBACK FAILED`. The same
happens when an older sha is deployed after a newer one (issue #59). In that case fix forward
(deploy a corrected commit), or restore the latest backup (next section).

### Backup freshness check

The `app` container mounts the host backup directory read-only at `/backups`
(`${HOMESERVER_BACKUP_DIR:-/opt/homeserver-backups}:/backups:ro`). The server health source reports
`backup_age_minutes` in its stored metrics: the age of the newest `homeserver-*.sql*` file, or `null`
when the directory is missing or empty (compose creates a missing host directory empty, so the app
still starts). Set `HOMESERVER_BACKUP_DIR` in `.env` if the backups live elsewhere on the host. Inside the
container the app reads `/backups` (setting `backup_dir`, default `/backups`; unset skips the check).

### Restore a backup

Backups are `/opt/homeserver-backups/homeserver-<timestamp>.sql.gz` (last 14 kept). They live on the same disk as the
database volume, so copy `/opt/homeserver-backups` off the machine now and then. Stop the app
so nothing writes while restoring, load the dump into the running database, start the app.
`.env` is mode 0600 owned by `homeserver-runner`, so run every `docker compose` command on the
server as `sudo -u homeserver-runner`, never as root:

```sh
cd /opt/homeserver
sudo -u homeserver-runner docker compose stop app
sudo bash -c "gunzip -c /opt/homeserver-backups/<file>" | sudo -u homeserver-runner docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" "$POSTGRES_DB"'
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

### Updating installed units, and reusing a database volume

- **Unit files are copied, not linked.** Bootstrap copies `homeserver-backup.service`,
  `homeserver-backup-failed.service` and `homeserver-backup.timer` into `/etc/systemd/system` once.
  Deploys do not refresh them, so after a repo change to any of these files, re-run
  `sudo bash /opt/homeserver/deploy/bootstrap.sh` on the server (it is idempotent: it re-copies the
  units, runs `systemctl daemon-reload` and re-enables the timer).
- **A leftover `homeserver_pgdata` volume keeps its old password.** Postgres only reads
  `POSTGRES_PASSWORD` when it first initialises the volume. If a volume with that name already
  exists from an earlier install and bootstrap generated a new `.env` password, the first deploy
  (and its rollback) fails to authenticate. Either copy the old password into `.env`, or, if the
  data is disposable, remove the volume (`docker volume rm homeserver_pgdata`) before deploying.
- **The GitHub SSH host key is pinned**, not fetched with `ssh-keyscan`. Bootstrap writes
  GitHub's published ed25519 key to the runner user's `known_hosts` after checking its fingerprint
  (`SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`). If GitHub rotates it, update the constants
  in `deploy/bootstrap.sh`.

### Restrict the runner to the Deploy workflow

The runner user is in the `docker` group (root-equivalent), so any workflow targeting its
label could take over the server. `deploy/runner-job-started.sh` is a job-started hook that
rejects every job except the `Deploy` workflow from `master` (event `workflow_run`), and
fails closed when the GitHub variables are missing. Install it once, after bootstrap:
`sudo bash /opt/homeserver/deploy/install-runner-hook.sh` (copies it to
`/usr/local/lib/homeserver/`, registers it with a root-owned systemd drop-in, restarts the
runner). Decisions go to `/var/log/homeserver-runner-hook.log`. Check it on the real runner
after installing: the next Deploy must still run and the log must say `allowed`; if Deploy is
rejected, the log shows the variable values the hook saw. Re-run the installer after changes
to the hook script (the installed copy is not updated by deploys).

### Known limits

- If the workflow times out mid-deploy, rollback is skipped; check the server by hand.
- Changes to `deploy.sh` itself take effect one deploy later (the running deploy used the old copy).
- `deploy.sh` refuses commits that are not on `origin/master` and skips (exit 0) commits older than the deployed one, so re-running an old workflow cannot downgrade the server.
- The self-hosted runner can run any workflow from this repo that targets its label (any
  branch or PR) until the job-started hook is installed (see above),
  so keep push access to the repo restricted.
- A failing backup is visible only in the journal (`journalctl -u homeserver-backup`).

## Instapaper archive

Once a night (`HOMESERVER_ARCHIVE_HOUR_UTC`, default 02:30 UTC) the hub saves a local copy (`<id>.html` and readable `<id>.txt`) of every Instapaper bookmark that has none yet: new saves first, then the backfill of the older ones. It is polite: an honest User-Agent, `HOMESERVER_ARCHIVE_RATE_PER_MINUTE` fetches a minute (default 5) and `HOMESERVER_ARCHIVE_RUN_CAP` per night (default 500), so a large library backfills over several nights. Failed, blocked and gone pages are not retried. A bookmark that has disappeared from Instapaper while we hold a copy is marked `gone` and the files are kept.

The Instapaper page shows the counter ("412 of 415 saved, 3 gone since you saved them"), an "offline copy" link per saved article and a Rescued list. `GET /instapaper/{id}/offline` serves the readable text (`text/plain`); `?format=html` serves the saved page with `Content-Security-Policy: sandbox ...` (no scripts, opaque origin), 404 when there is no copy. `get_reading_list` items carry `offline` (a local copy exists; `archived` stays Instapaper's own archive) and the result has `copies` and `rescued`.

Disk guard: the run stops cleanly when free space is below `HOMESERVER_ARCHIVE_MIN_FREE_MB` (default 5000) or the archive reaches `HOMESERVER_ARCHIVE_MAX_MB` (default 10000). Server health then shows a warning, and the Hub data dashboard shows the last run. The files live in `HOMESERVER_ARCHIVE_DIR` on the host (default `/opt/homeserver-archive`, must be writable by uid 10001); `deploy/backup.sh` adds `archive-<stamp>.tar.gz` next to the database dump while the archive is at most `ARCHIVE_MAX_BYTES` (default 10 GB), and skips it with a message otherwise.

Privacy: the archive holds full copies of pages you read, including pages that were behind a login in your browser only if they were publicly fetchable; only the server (and its backups) has them, nothing is sent anywhere, and the Grafana read-only view sees only run counts.

### Night scribe spike (local LLM, off by default)

`compose.llm.yaml` is an optional Ollama overlay (`COMPOSE_FILE=compose.yaml:compose.llm.yaml`), capped by `LLM_MEM_LIMIT` (default 3g), port bound to loopback. Settings, all off or inert until enabled: `HOMESERVER_LLM_ENABLED` (default false), `HOMESERVER_LLM_BASE_URL`, `HOMESERVER_LLM_MODEL`, `HOMESERVER_LLM_GIST_HOUR_UTC` (default 4), `HOMESERVER_LLM_MAX_PER_NIGHT` (default 50). Measurement procedure and go/no-go checklist: `docs/llm-spike.md`.

Ark (offline Wikipedia via `compose.kiwix.yaml`, `deploy/ark-fetch.sh`, `HOMESERVER_ARK_URL`, blank = off): `docs/ark.md`.
Detour price (cheap errands on the drive home; Day card, brief line, Hub data panels): `docs/detour.md`, wiki page `Detour price`.

### Plain-text life (daily markdown files)

With `HOMESERVER_VAULT_ENABLED=true` the hub writes one markdown file per finished day, `YYYY/MM/YYYY-MM-DD.md`, into `HOMESERVER_VAULT_HOST_DIR` on the host (default `/opt/homeserver-vault`, create it and make it writable by uid 10001; it is mounted at `/data/vault`). It is a plain folder: open it as an Obsidian vault, grep it or sync it. The job runs at `HOMESERVER_VAULT_HOUR_LOCAL`:`HOMESERVER_VAULT_MINUTE_LOCAL` (default 01:00 local) and writes yesterday. Writes are atomic and a file is rewritten only when its content changed, so a second run changes nothing. Days with nothing to say get no file. Disk guard: nothing is written while free space is below `HOMESERVER_VAULT_MIN_FREE_MB` (default 1000); the reason is logged. `HOMESERVER_VAULT_INCLUDE_MOOD=false` leaves the mood section out.

One-off backfill of the past two years (safe to re-run, days that already have a file are skipped, so it resumes after a stop):

```
docker compose exec app python -m homeserver.vault backfill --days 730
```

Open and sync the folder (the host path is `HOMESERVER_VAULT_HOST_DIR`, default `/opt/homeserver-vault`; the container only writes to it, nothing is read back into the hub):

- Obsidian: "Open folder as vault" and pick that host folder (or a copy synced to your laptop or phone). Treat it as read-only: the next nightly run rewrites a day file whose content changed, so edits to a hub-written file are overwritten. Keep your own notes in another folder.
- Syncthing: add the host folder as a "Send Only" folder on the server and share it with your devices, so nothing you do elsewhere flows back into the hub.
- Monitoring: the Hub data dashboard in Grafana has "Plain-text life: files written per night" and "Plain-text life: last run and last error" (a low-disk stop shows up as the last error).

### Spoken brief

Every day at 06:30 local time (`HOMESERVER_SPOKEN_BRIEF_HOUR_LOCAL`, `HOMESERVER_SPOKEN_BRIEF_MINUTE_LOCAL`, timezone `HOMESERVER_TIMEZONE`) the hub turns today's brief into a 60 to 90 second MP3 with the Piper voice `en_GB-alan-medium` (spike: `docs/spoken-brief-spike.md`). `speech.py` spells out numbers, times ("07:40" becomes "seven forty"), dates and units first. Files are `YYYY-MM-DD.mp3` in `HOMESERVER_BRIEF_DIR` on the host (default `/opt/homeserver-brief`, create it and make it writable by uid 10001), the newest 14 are kept. The result is in the `spoken_brief` source status (last success or last error). A failed run keeps the old files and never affects `/health`. Piper, `lameenc` and the 63 MB voice are installed into `/opt/piper` and `/opt/piper-voices` by the Docker build; if that download fails the build still succeeds and the job reports the error. Set `HOMESERVER_SPOKEN_BRIEF_ENABLED=false` to switch it off. The audio is for private use only (the voice licence), never publish the files.

#### Subscribe in a podcast app

The files are also a private podcast. `GET /brief/feed.xml` is an RSS 2.0 feed (iTunes tags, one item per stored MP3, `itunes:block` so directories ignore it) and `GET /brief/audio/YYYY-MM-DD.mp3` serves a file with range requests (seek and resume). Podcast apps cannot send headers, so both accept the read-only `feed:read` token as `?token=`, exactly like the calendar feed, and nowhere else: mint one with `homeserver token create podcast --scope feed:read` (or use the calendar-feed token from the Access page, which works for both) and add `http://<hub>:8000/brief/feed.xml?token=<token>` as a podcast by URL. The enclosure links in the feed carry the same token. Reachable on the home network until remote access (#484) lands, so let the app download over home Wi-Fi before you leave. The brief card on the Day screen shows a "Listen" button when today's file exists. Run time and size per day are on the Hub data dashboard ("Spoken brief" panels).


## Commute

With a TomTom key and home/work coordinates set, the hub samples the drive time every 5 minutes in the
commute windows and every 10 minutes at all other times (see `.env.example`). `GET /commute?days=14` (1-90 days; 404 until the first sample) and the
MCP tool `get_commute(days=14)` return, per direction (`home_to_work`, `work_to_home`), the latest
sample, the typical (median) travel seconds per weekday (0 = Monday) and hour of day in the home
time zone, and the slowest sample, plus `as_of` and a `stale` flag.

## Space weather

The `space_weather` source reads NOAA's planetary Kp index with its 3-day forecast (no key, every 3 hours) and keeps one record per 3-hour slot, flagged observed, estimated or predicted. It shows on the Hub data Grafana dashboard ("Space weather: Kp index"). Settings: `HOMESERVER_SPACE_WEATHER_INTERVAL_MINUTES`, `HOMESERVER_SPACE_WEATHER_MAX_AGE_MINUTES`.

## Personal inflation

The YNAB source also stores `transaction` records (id, date, amount, category and split parts only; never payee, memo or account), back-filled two years on the first run and then synced as a delta. They feed the event price tags ("usually ~340 kr" for an event whose kind you have paid for before, silent under 3 earlier occurrences). `HOMESERVER_YNAB_DISCRETIONARY_CATEGORIES` (comma list of category names, case-insensitive, default `Eating out,Fun,Entertainment,Restaurants,Hobbies`) says which categories count.

The `inflation` source reads Statistics Denmark's consumer price index (Statbank table PRIS01) for the commodity groups in `HOMESERVER_INFLATION_CATEGORY_MAP` (`YNAB category group=PRIS01 code`, semicolon separated, for example `Groceries=02;Housing=04`; empty means the source is off and nothing is stored). Once a day (monthly figures) it stores one `pris` record per group and month with the index and the percentage change against the same month a year earlier, plus the attribution line "Source: Statistics Denmark". It shows on the Hub data Grafana dashboard ("Personal inflation: index and change vs last year"). Settings: `HOMESERVER_INFLATION_INTERVAL_MINUTES`, `HOMESERVER_INFLATION_MAX_AGE_MINUTES`.

`GET /sky-tonight` (MCP `get_sky_tonight`) combines that Kp forecast with the hourly cloud cover now kept in the `weather` records, local sun and moon maths and the calendar: it returns an aurora window when Kp reaches `HOMESERVER_SKY_KP_THRESHOLD` (default 5) in a dark stretch with cloud below `HOMESERVER_SKY_CLOUD_MAX_PCT` (default 40), `null` otherwise. `HOMESERVER_SKY_SHOW_STARS=true` also returns a `stars` variant on clear dark nights. `free` is false when a calendar event overlaps the window.

The `weather` records also carry a `daily` list (`date`, `sunrise`, `sunset` as UTC ISO text, `daylight_seconds`) for the next 16 days, requested with `daily=sunrise,sunset,daylight_duration`; `homeserver.daylight.sunset_after_again` turns it into the winter countdown ("sunset after 16:00 again on <date>").

## Data diet

The `data_diet` source measures what the database weighs, once a week (and again after every restart, at most one row per table and day): per table the total, table and index bytes plus live and dead row counts (`pg_total_relation_size`, `pg_stat_user_tables`), the payload bytes and row count per source inside the shared `records` table, and one sample per nightly dump. `deploy/backup.sh` appends the dump's time, size and duration (and the archive's size) to `backup-sizes.log` next to the dumps (trimmed to 400 lines); the hub reads it through the read-only `/backups` mount. A missing log (dev host, first run) is not an error. Only counts and bytes are stored. Panels: "Data diet: ..." on the Hub data Grafana dashboard. Settings: `HOMESERVER_DATA_DIET_INTERVAL_MINUTES`, `HOMESERVER_DATA_DIET_MAX_AGE_MINUTES`.

## Claude usage

The hub can count Claude Code token usage from the session transcripts (`~/.claude/projects/**/*.jsonl`).
Only counts, model, project and hour are stored, never prompt or response text. To enable it, set
`HOMESERVER_CLAUDE_USAGE_DIR` in `/opt/homeserver/.env` and deploy: compose mounts it read-only at
`/claude-projects` and the source `claude_usage` appears in `GET /sources`. The app runs as uid 10001 and
cannot read `~/.claude/projects` (mode 600 files in a private home), so point it at a readable copy kept
up to date by `deploy/claude-usage-sync.sh` (`sudo install -d -o 10001 -g 10001 -m 700 /var/lib/claude-usage`, then
cron `*/5 * * * * sudo -n env CLAUDE_USAGE_SRC=$HOME/.claude/projects /opt/homeserver/deploy/claude-usage-sync.sh`, and
`HOMESERVER_CLAUDE_USAGE_DIR=/var/lib/claude-usage`). The copy is owned by the app uid with mode 600/700, so no
other local user can read the prompt text in it. Unset (the default) it
is off. Hourly records (kind `usage_hour`, one per hour, model and project) are updated every 10
minutes from remembered file offsets (kind `usage_offset`).

## Films (Letterboxd)

Set `HOMESERVER_LETTERBOXD_USER` to a public Letterboxd username and the hub reads its diary RSS
feed. `GET /films?days=90` (1-3650 days; 404 until the first fetch) and the MCP tool
`list_films(days=90)` return the recent entries newest first, the number of films per month of the
current year, the average rating (unrated ignored), plus `as_of` and a `stale` flag.

### Watchlist import

`python -m homeserver.sources.letterboxd.import_csv --watchlist watchlist.csv` imports a Letterboxd
`watchlist.csv` export (Date, Name, Year, Letterboxd URI) as `film_watchlist` records. The CSV is the
whole list: re-importing replaces the stored set, so films removed on Letterboxd disappear, and
importing the same file twice changes nothing. Malformed rows are skipped and counted. Read it with
`homeserver.queries.get_watchlist`.

### Watchlist sync

With `HOMESERVER_LETTERBOXD_USER` set, the `letterboxd_watchlist` source also reads the public
watchlist page once a day (the owner has permission for this; do not enable it for an account
without it). It stores the same `film_watchlist` records as the CSV import and drops films that left
the list. It sends one request per page with an honest User-Agent, never works around a block, and
keeps the previous list if a fetch fails or reads fewer films than the page says there are.

### What next (films and books)

`GET /what-next?kind=film|book&minutes=&mood=` and the MCP tool `what_next(kind="film",
minutes=None, mood=None)` return `{profile, request, guidance}`. The profile is built from the
Letterboxd diary (everything watched, favourites rated 4.0 or more, disliked 2.0 or less, the 15
latest watches, the rating distribution) or, for `book`, from the current library loans and
reservations. The hub recommends nothing and calls no external service. Ask Claude "what should I
watch tonight, I have 90 minutes and want something light": it calls the tool, then follows
`guidance` and suggests 3 titles from its own knowledge that are not in `watched`, fitted to the
time and mood. An unknown `kind` gives 422 (REST) or a tool error (MCP).

## Birthdays

Birthdays and gift ideas are stored in the hub itself (LAN-only, no authentication, like the rest of
the API). `GET /birthdays?within=14` lists the upcoming ones (soonest first, empty list when none),
`GET /birthdays/people` lists everyone with their gift ideas, `POST /birthdays/people` (`name`,
`month`, `day`, optional `year`, `notes`) adds a person, `DELETE /birthdays/people/{id}` removes
one, `POST /birthdays/people/{id}/gifts` (`text`) adds a gift idea and `DELETE /birthdays/gifts/{id}`
removes it. Invalid dates or empty text give 422, unknown ids 404.

The MCP server has `upcoming_birthdays(within_days=14)` (read-only) and two additive write tools,
`add_birthday(name, month, day, year?, notes?)` and `add_gift_idea(person, text)`; the person is
matched by name ignoring case, and an unknown or ambiguous name is an error that lists the
candidates instead of a guess.

## Tripwires

A tripwire says "tell me when X crosses Y": `POST /tripwires` (`text`, `predicate`, `rearm?`) arms one,
where `predicate` is `{source, field, comparator, threshold, for_hours?}` from a closed vocabulary
(`GET /tripwires/vocabulary`; a bad predicate is a 422 naming the allowed values).
`GET /tripwires?state=open|fired` lists them and `DELETE /tripwires/{id}` cancels one (404 if
unknown). The MCP server has `list_tripwires` (also returns the vocabulary), `add_tripwire` and
`cancel_tripwire`.

## Goals

Goals have a `name`, a `metric`, a positive `target`, an optional `unit` and a period. `metric` is
`manual` or a built-in key (`films_watched`, `library_loans`); unknown keys give 422.
`POST /goals` (`name`, `metric`, `target`, `unit?`, `period_start`, `period_end`) creates one
(`period_end` must be after `period_start`), `GET /goals` lists the active ones,
`POST /goals/{id}/entries` (`amount`, `entry_date?`, `note?`) logs progress on a `manual` goal
(422 for other metrics) and `DELETE /goals/{id}` archives the goal (it is kept, not deleted).

The MCP server has the write tools `add_goal` and `add_goal_entry`, so goals can be set by talking
to Claude, for example "set a goal to read 12 books in 2027": `add_goal(name="Read 12 books",
target=12, unit="books", period_start="2027-01-01", period_end="2027-12-31")`, then "I finished a
book": `add_goal_entry(goal_id=1, amount=1)`.

## Calendar feed

The hub publishes a read-only ICS feed of what it derives itself: library loans due and reservations ready for
pickup, upcoming birthdays (plus a "buy gift" nudge 7 days before), and goal period ends. Subscribe once and the
events show up in the normal calendar app with the phone's own alarms. Details: wiki page `Calendar feed`.

1. Open **Access** in the web app (signed in with Google) and tap **Create feed link** in the Calendar feed section.
   The `webcal://` link is shown once: tap **Copy link** and send it to the phone (for example by a note to yourself).
2. iPhone/iPad: Settings -> Calendar -> Accounts -> Add Account -> Other -> Add Subscribed Calendar, paste the link.
   Android (Google Calendar): the app cannot add a subscription itself; on calendar.google.com choose Other calendars
   -> From URL, paste the same link with `webcal://` changed to `https://`, and it syncs to the phone.
3. Which kinds are included is set on the server: `HOMESERVER_FEED_INCLUDE_BIRTHDAYS`, `_GOALS`, `_LIBRARY` (default
   on) and `HOMESERVER_FEED_INCLUDE_TITLES` (default off: events say "Library: loan due" without the book title).

Privacy: the link carries a token and anyone who has it sees these events. It opens only `/feed/calendar.ics`, nothing
else. **Rotate** makes a new link and kills the old one; **Revoke** kills it (a revoked link answers 401, so the
calendar app shows an error until you subscribe again). The token expires after a year.

## HTTPS on the LAN (needed for Cast)

Cast needs an HTTPS receiver URL, and an HTTPS page cannot frame plain HTTP, so the hub needs a trusted
HTTPS name on the LAN (epic #450; the domain choice is a human decision, see the linked issue there).
`compose.https.yaml` is an optional overlay with a Caddy proxy in front of the hub. Nothing changes
unless you enable it; no port forwarding is needed or wanted, the hub stays off the internet.

- DNS: create a record `hub.<domain>` -> `10.0.0.183` (the server's LAN IP) at your DNS provider.
  Let's Encrypt validates the name through the DNS challenge (the DNS API token), not through the
  internet, so the record may point to a private address.
- Secrets: `sudo bash /opt/homeserver/deploy/set-secret.sh CADDY_DNS_API_TOKEN`. Set
  `HOMESERVER_PUBLIC_HOST=hub.<domain>` in `.env`, and `HOMESERVER_HOST=10.0.0.183` so Caddy listens on
  the LAN IP only (80 redirects to 443). The default DNS plugin is DuckDNS (a free `<name>.duckdns.org` name whose record points to 10.0.0.183; the token is the one shown on duckdns.org); for another provider
  change `CADDY_DNS_PLUGIN` in `deploy/caddy/Dockerfile` and the `dns` line in `deploy/caddy/Caddyfile`.
- Enable: add `COMPOSE_FILE=compose.yaml:compose.https.yaml` to `.env`, then `docker compose up -d --build`.
  The overlay also adds the name to `HOMESERVER_ALLOWED_HOSTS`. Check `https://hub.<domain>/health`.
- Renewal: automatic, Caddy renews the certificate before it expires (state in the `caddydata` volume).
- Roll back: remove the overlay from `COMPOSE_FILE` and run `docker compose up -d --remove-orphans`.

## Cast displays

`homeserver cast show "<friendly name>"` starts the Day screen on a Cast display (the Nest Hub in the
kitchen, the smart clock in the bedroom); `homeserver cast quit "<friendly name>"` stops it. The page
Google loads is `/cast-receiver.html` (served by the hub, see HTTPS above).

- Install the optional dependency: `uv sync --extra cast` (the hub image and tests do not need it).
- Settings: `HOMESERVER_CAST_APP_ID` (the custom receiver's app id) and optionally
  `HOMESERVER_CAST_DEVICES=Kitchen=10.0.0.135,Bedroom=10.0.0.165` (name=ip, used when discovery misses
  a device; the addresses are examples only).
- Owner steps (register the receiver app, add the devices as test devices): see the human issue linked
  from epic #450. An app that is not approved is accepted by the device (`USER_ALLOWED`) but never
  starts; the command then exits non-zero with a message saying so.
- DashCast is a dead end: it cannot be pointed at this page reliably. Do not retry it.

## Observability

An optional Grafana + Loki stack shows the cron agent logs; see [docs/observability.md](docs/observability.md).

## Command line client

The `hub` command (today, brief, next, tasks, health, runway, status-line) is documented in [docs/hubctl.md](docs/hubctl.md).

## Weekly review

`GET /weekly-review?week_start=YYYY-MM-DD` (a Monday not in the future, default the last full
week; otherwise 422) returns the week's aggregates against the week before, per section, plus
`sources_missing`. The MCP tool `get_weekly_review(week_start=None)` returns the same data plus a
`guidance` text for Claude (fixed section template, about 300 words, plain, pattern-oriented,
ending with reflection questions); the hub itself never calls an LLM. Delivery v1 is on demand
through MCP. A web screen and a scheduled Sunday run are out of scope here (separate later issues).

## Side quests

Once per period (Sunday and Thursday) the hub proposes one "side quest" from What's on: an event that
fits a free weekday evening (18-22) or weekend afternoon (12-18) in the next 7 days over the calendar
and timed Todoist tasks, scored on your taste profile, kind variety and (for outdoor kinds) the
weather. Indoor kinds (film, exhibition, concert, theatre) are on by default. There are no
environment settings: the period days and kinds are constants in `quest.py`.
`GET /quest` (MCP `get_quest`) returns the pick and one alternative and creates the proposal on the
first request of a period; `POST /quest/{id}/accept|swap|went` change its state (swap once per
period; an accepted quest is stamped `went` when a calendar event with the same title has started).

Two lines reuse this state and never create a proposal themselves:

- The daily brief gets `Side quest: Wed 19:30 Kunsten late opening` (also in `sections.heads_up`) on a
  Sunday or Thursday while a proposal is open (proposed or accepted) and has not started. It is dropped
  after the sky line when the brief is over six lines.
- The weekly review gets `quest_line`, e.g. `Quests done this month: 3 (last stamp: Dune, 19 Nov)`,
  for the month the week ends in. It is `null` when no quest was done or proposed that month.

## Lifelog timeline

`GET /timeline?from=&to=&sources=&limit=` merges events of weather, calendar, todoist, garmin,
library and github into one oldest-first list. Dates are local days (`YYYY-MM-DD`), default the
last 7 days, at most 92 days; an unknown source or bad range is 422; `limit` is clamped to
1-500. The answer has `truncated` and `sources_missing`. The MCP tool
`get_timeline(from_date, to_date, sources, limit)` returns the same plus a `guidance` hint to ask
for a narrower range when truncated.

`GET /timeline/find-days?condition=&activity_type=` (MCP `find_days`) lists the days of the last
year matching a condition, newest first, at most 30, each with that day's timeline. Conditions:
`snow`, `rain`, `frost`, `clear`, `activity` (optionally one `activity_type`), `poor_sleep`
(under 6 h) and `library_due`; an unknown one is a 422 listing the valid values.

## Handing the agents a task

Open the hub web app, tap **Backlog** (next to Admin on the Day screen), enter the admin token once (kept on
the device), then type a title and optional details. Tick **Needs me** if you have to do part of it. **Add
task** creates a `feature` GitHub issue (`POST /admin/tasks`) and puts it on the project board; it shows up in
the list below as `queued`, then `working` once an agent picks it up and `in review` when a PR is open.

## Remote access

Design and threat model: `docs/superpowers/specs/2026-11-26-remote-access-design.md` (epic #484).
Plan: Tailscale first (a private tailnet, nothing public), hub-side authentication underneath it, public
exposure and claude.ai later. **Nothing in this repo opens a port, changes the router or creates DNS.**

### How requests are authenticated

Every HTTP request (REST, the `/mcp` mount, the web catch-all) is checked before any handler runs. Default
deny. Allowed are: `GET /health`, the static web shell (non-API paths), the reserved `/auth/*` sign-in
paths, a valid machine token, or a request that arrives **directly** from a trusted network.

- **Trusted network** (`HOMESERVER_TRUSTED_NETWORKS`, comma separated CIDRs): the kitchen tablets keep working
  without login with the `read` and `write:additive` scopes. Never trusted, whatever the address: loopback,
  addresses in `HOMESERVER_UNTRUSTED_ADDRESSES` (put the server's own LAN IP there), and any request carrying
  `X-Forwarded-*`, `Forwarded`, `X-Real-IP`, `Via`, `CF-*` or `Tailscale-*` headers. That is why a
  `tailscale serve` request (from the server's own IP, with `Tailscale-User-*` headers) must present a token.
- **Machine token**: `Authorization: Bearer hs_<id>_<secret>`. Stored only as a SHA-256 hash, 90 days by default
  (max 365), revocable at once. Never accepted in the query string.
- **Scopes** (each includes the ones above it): `read` (GET, MCP read-only tools), `write:additive` (POST/PUT,
  MCP add-tools), `write:destructive` (DELETE, PATCH, `POST /admin/undo`), `admin`. Unknown methods and
  unknown MCP tools need more than read.
- Denials are logged as `auth_denied ...` (method, path, client address, reason; never headers, cookies, query
  strings or bodies).

Tokens, on the server (the secret is printed once):

```sh
cd /opt/homeserver && docker compose exec app homeserver token create claude-code-laptop --scope read
docker compose exec app homeserver token list
docker compose exec app homeserver token revoke claude-code-laptop
```

Claude Code over the tailnet or LAN with a token:
`claude mcp add --transport http homeserver https://<tailnet-name>/mcp --header "Authorization: Bearer <token>"`.

### Safe rollout (do it in this order, each step reversible)

1. Deploy. `compose.yaml` passes `HOMESERVER_AUTH_ENFORCE` through with the default **false**, so a deploy
   changes nothing for the tablets.
2. Set the tablets' range and the server's own address (`sudo bash /opt/homeserver/deploy/set-secret.sh
   HOMESERVER_TRUSTED_NETWORKS`, then `HOMESERVER_UNTRUSTED_ADDRESSES`). With enforcement still off, watch
   `docker compose logs app | grep auth_denied`: every line is a client that would be blocked. The tablets must
   not appear there.
3. Set `HOMESERVER_AUTH_ENFORCE=true` and restart. Check a tablet, then `curl -i http://<hub>/sources` from a
   machine outside the trusted range (expect 401).
4. Roll back by setting `HOMESERVER_AUTH_ENFORCE=false` again.

### Browser sign-in (Google)

Outside the trusted LAN the web app shows a "Sign in with Google" screen. There are no passwords in the
hub: Google (with the owner's passkey/MFA) proves who it is, and only the configured owner gets in.

- Reuses the Google OAuth client of the Calendar source (`HOMESERVER_GOOGLE_CLIENT_ID/SECRET`). In the Google
  Cloud console add `https://<tailnet-name>/auth/callback` to that client's authorized redirect URIs
  (scopes `openid email` need no verification; keep yourself as a test user).
- Settings (`sudo bash /opt/homeserver/deploy/set-secret.sh <NAME>`): `HOMESERVER_AUTH_REDIRECT_URI` (the same
  URL), `HOMESERVER_OWNER_EMAILS` (your Google address; verified emails only) and, once known,
  `HOMESERVER_OWNER_SUB` (after the first sign-in the log line `auth_login_ok ... sub=<id>` shows it; pinning
  it is stricter than the email). Sign-in stays off until one of them and the redirect URI are set.
- Session: random id in an `__Host-` cookie (Secure, HttpOnly, SameSite=Lax), only its hash is stored; 12 hours
  idle, 14 days at most; the session may use every scope up to `write:destructive`. Every write needs the
  `X-Requested-With: homeserver` header (the web app adds it), which a malicious page cannot send. There is no
  CORS. `POST /auth/logout` ends this session, `POST /auth/logout-all` every session.
- Abuse: 10 bad tokens or failed sign-ins within 5 minutes lock that client address out for 15 minutes
  (`429` with `Retry-After`; the log says `auth_locked_out`/`auth_rate_limited`). Responses carry
  `X-Content-Type-Options`, `Referrer-Policy: no-referrer`, a CSP for `base-uri`/`object-src`/`form-action`,
  `Cache-Control: no-store` on API answers and HSTS when the request came over HTTPS.
- Sign-in events are logged without secrets: `auth_login_ok`, `auth_login_failed`, `auth_logout`,
  `auth_locked_out`, `auth_denied`.

Known limits: scripts on the server that call the API need a token. Cast displays behind the HTTPS overlay
keep the trusted-LAN rule: `compose.https.yaml` sets `HOMESERVER_TRUSTED_PROXY_HOSTS=caddy`, so a request from the
Caddy container with one `X-Forwarded-For` address inside `HOMESERVER_TRUSTED_NETWORKS` (and not in
`HOMESERVER_UNTRUSTED_ADDRESSES`) is trusted; any extra proxy hint (Tailscale-*, Via, ...) still needs a token.
Caddy only listens on the LAN IP and overwrites a client-supplied `X-Forwarded-For`. Tokens and browser sessions are listed and
revoked on the **Access** page (`#/access`, only from a browser signed in with Google); new tokens are made on the
server with `homeserver token create` because the secret is shown once.

Monitoring: auth events (denied requests, failed/successful sign-ins, rate limits) are stored without secrets in
`auth_event` (kept 90 days) and charted in the "Auth:" panels of the Hub data dashboard. After exposing the hub, run
the checklist in [docs/remote-access-verification.md](docs/remote-access-verification.md).

## MCP

Read-only MCP server with tools `get_weather`, `source_status`, `list_tasks`, `list_events`, `get_today`, `get_library`, `get_commute` and `list_films`. Connect
Claude Code on the LAN, using the host and port from `.env`:

```sh
claude mcp add --transport http homeserver http://<HOMESERVER_HOST>:<HOMESERVER_PORT>/mcp
```

Then ask for the current weather. The server is LAN-only: claude.ai in the
cloud cannot reach it. With authentication enforced, add a token (see Remote access).

## Local development

```sh
uv sync --extra garmin        # install dependencies
uv run pytest                 # unit tests (integration tests skip without a database)
uv run ruff check . && uv run ruff format --check . && uv run --extra garmin mypy src
```

`mypy` needs the `garmin` extra: without it `import garminconnect` in `sources/garmin/` is reported as
`import-not-found`. A plain `uv sync` removes the extra again, so keep `--extra garmin` on the command.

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

### Web app

The tablet page lives in `web/` (React + TypeScript, built with Vite; design:
[docs/superpowers/specs/2026-11-23-web-frontend-design.md](docs/superpowers/specs/2026-11-23-web-frontend-design.md)).
The Docker image builds it and the hub serves it at `/`; no Node is needed on the server.
Unknown API paths (`/weather/...`, `/today/...`, ...) stay JSON 404s and never fall back to the app.

```sh
cd web
npm ci
npm run typecheck && npm run lint && npm test   # checks (also run in CI)
npm run build                                   # writes web/dist
npm run e2e                                     # browser smoke test (needs `npx playwright install chromium webkit`)
```

To see it from a local hub: `HOMESERVER_WEB_DIST=web/dist uv run uvicorn ...` (without the
variable the hub serves only the API), or `npm run dev` for the Vite dev server (it proxies `/health`).

## Night shift card and "new" dots

The Day screen shows one short line, "While you were away: 3 merged, 1 hiccup" (from
`GET /night-shift`), with a Details link to `#/away/details` (shipped, new records per source with
their kinds, hiccups) and Dismiss. It appears only when this browser had not been used for 6 hours
(a heartbeat in localStorage `night-shift-last-active`), and then covers the time since it was last
used; the details page works any time and marks things seen (`night-shift-last-seen`). New records
count a row once, when it is first stored (`records.first_seen_at`, kept by re-saves), and leave
out housekeeping kinds (`*_snapshot`, `*_sample`, run logs, readings; see `HOUSEKEEPING_KINDS`).
A source badge in the Sources row gets a small dot when
`/night-shift` counts new records for it since that page was last opened here (`source-seen:<id>`
in localStorage, set when the page opens); sources without a page never get a dot.

## Bridge days

`GET /calendar/bridge-days` (MCP tool `get_bridge_days`) lists the bridge days (klemmedage, see
`/calendar/day-kinds`) of the next 12 months that are free in the calendar, most days off first,
then earliest: `days_off` is the block of days off you get by taking the day off ("Fri 14 May is a
bridge day: take it off and get 4 days"). The synced calendar only reaches 14 days ahead, so later
days count as free (`calendar_checked` is false). `line` is the best one within 8 weeks; the Day
screen shows it only when it is not null. The weekly review carries `bridge_line` ("Bridge days
ahead: ..." with the top three).

## Before you go and re-entry

`GET /pocket` (MCP tool `get_pocket`) lists what to take when you leave: library books due within 3
days, umbrella/jacket for the forecast at the guessed return time, gift ideas for today's
birthdays, Todoist tasks labelled `POCKET_ERRAND_LABEL` (default `errand`) and the comma separated
`POCKET_ALWAYS` list. Return time: end of the last timed calendar event today, else the usual
weekday away interval, else 17:00. `leave_by` is the median weekday departure of the last 30 days
(fallback 08:00) and `show_from` is 45 minutes before it. A source without data adds nothing.
The Day screen card "Take with you" shows in that window when the list is not empty; see
`docs/pocket-check.md` for the settings and NFC/QR setup.

`GET /light` (MCP tool `get_light`) names the best free daylight slot of a short winter day from
the stored sunrise/sunset, the hourly cloud cover and the calendar: least cloud, then the longer
stretch, at least 15 minutes ("Best light: 11:40-12:20, 35% cloud, 20 free minutes"). `status` is
`slot`, `no_slot` ("No free daylight today"), `long_daylight` (daylight of `LIGHT_MAX_DAYLIGHT_HOURS`,
default 9, or more) or `unknown`. The Day screen shows a note only for `slot`.

The weekly review has a `light` section, `estimated_outdoor_daylight_minutes`: the minutes the
owner's phone was off the Wi-Fi (presence away blocks, at least 30 minutes and under 24 hours)
between sunrise and sunset, against the week before. It is an estimate (a phone off the Wi-Fi is
not necessarily outdoors); time outside daylight never counts. A Monday job stores last week's
figure as the record `light/weekly` for the Hub data panel "Light budget".

`GET /nature` (MCP tool `get_nature`) gives the notable bird line (rare nearby, first of the season
or unusually many), the top species of the last two weeks and when the source last fetched. `note`
is the one Day-screen line, extended with "you are free this evening" and "clear sky expected" from
the calendar and stored cloud cover; `status` `stale` (no fetch for 14 days) or `unknown` gives no
note. The weekly review carries the same line as `nature_line`.

`GET /novelty` (MCP tool `get_novelty`) reads the weekly novelty snapshots: `index` is the mean
over the scored domains (calendar items, films, authors, activities; 1 is all new), `stalest` the
lowest domain and `line` says it in words ("0 new calendar items in 5 weeks"). The weekly review
carries `line` as `novelty_line`. `note` and `nudge` (one upcoming What's on event that is not a
seen film) are set only after 3 consecutive weeks with an index below 0.15, and drive the Day-screen
note; `status` `stale` (no snapshot for 14 days) or `unknown` gives none.

`GET /fjord` (MCP tool `get_fjord`) reads the DMI tide gauge at Alborg Ost (source `fjord`): the latest
`level_cm`, `unusual` when it is at or above the 98th percentile of its own history (once 30 days are
stored) or else at or above `FJORD_SURGE_LIMIT_CM` (default 100), the `basis` and `threshold_cm`, the
water temperature and this month's high, low and mean temperature. `line` is the Day-screen text and is
set only when the level is unusual and fresh (`status` `stale` or `unknown` gives none). The weekly
review carries `fjord_line` (last month's highest and lowest level and water temperature) in the
first review of a month only.

`GET /reentry` (MCP tool `get_reentry`) answers from the away detector: `state` is `before` (a
trip starts within `REENTRY_LEAD_DAYS`, default 3), `away`, `back` (a trip ended less than
`REENTRY_BACK_DAYS` ago, default 2) or `none`. Before a trip it returns loans, birthdays and tasks
falling due inside it plus the home weather. After it, `back.lines` holds at most 5 ranked lines
(3 on the first day), `hidden_overdue` counts overdue items without a line and `back.show_all`
lists everything; overdue tasks only appear there.
