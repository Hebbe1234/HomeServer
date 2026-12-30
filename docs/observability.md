# Observability: agent logs in Grafana

An optional stack shows the logs of the cron agents (the implementer, the breakdown job, the issue janitor, the PR merger, the ideas agent, the homework desk, the impact-map build and the shipped-log explainer) in Grafana.
Promtail reads the log files, Loki stores them, Grafana shows them. It is not part of the default stack.

## Log in

Open `http://<HOMESERVER_HOST>:3000` (the default port is `GRAFANA_PORT`, 3000). Anonymous access and
sign-up are off, so you must log in with `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD`. The home page is
the provisioned dashboard "Agent runs": run timeline per job with exit code (0 ok, 1 failure, 124 timeout),
latest summary per job, run count and last-run time per job, and the logs with a `job` filter and free-text search.

## Turn it on

The stack lives in a separate compose file, enabled in the server `.env` with
`COMPOSE_FILE=compose.yaml:compose.observability.yaml` (not a compose profile, because compose would then demand
the Grafana password for every deployment). On the server:

```bash
sudo bash /opt/homeserver/deploy/set-secret.sh --no-apply GRAFANA_ADMIN_USER GRAFANA_ADMIN_PASSWORD GRAFANA_DB_PASSWORD
sudo bash /opt/homeserver/deploy/set-secret.sh COMPOSE_FILE   # enter compose.yaml:compose.observability.yaml
```

The password is read from a hidden prompt and never shown. The one-time owner steps are #144 (create the log
directory and point the cron jobs at it) and #145 (set the login, enable the stack, check the dashboard).
Optional image pins: `LOKI_IMAGE_TAG`, `GRAFANA_IMAGE_TAG`, `PROMTAIL_IMAGE_TAG`.

## Where the logs come from

`AGENT_LOG_DIR` (default `/var/log/homeserver-agents`) is mounted read-only into Promtail, nothing else is.
The file name prefix decides the `job` label and the timestamp in the name becomes the `run` label:

| File                              | `job`         |
| --------------------------------- | ------------- |
| `run-<YYYYMMDD-HHMMSS>.log`       | `implementer` |
| `breakdown-<YYYYMMDD-HHMMSS>.log` | `breakdown`   |
| `janitor-<YYYYMMDD-HHMMSS>.log`   | `janitor`     |
| `merger-<YYYYMMDD-HHMMSS>.log`    | `merger`      |
| `ideas-<YYYYMMDD-HHMMSS>.log`     | `ideas`       |
| `shipped-plain-<YYYYMMDD-HHMMSS>.log` | `shipped-plain` |
| `homework-<YYYYMMDD-HHMMSS>.log`  | `homework`    |
| `impact-<YYYYMMDD-HHMMSS>.log`    | `impact`      |

Each file starts with `== <iso ts> start` and ends with `== <iso ts> exit <code>`; the exit code is stored as
structured metadata `exit_code`, for example `{job="breakdown"} | exit_code="124"` finds timeouts.

### Colours

The dashboard opens on the last 24 hours. The run timeline has one bar per 15 minutes, labelled with the start of its window (a run at 21:00 counts in the 21:00 bar and its tooltip says 21:00; a negative `offset` does this), and colours each agent with its own fixed colour (the exit code stays in the legend, for example
"janitor exit 124"): neon colours: implementer cyan (`#00F0FF`), breakdown magenta (`#FF2BD6`), janitor lime (`#B6FF00`), merger orange (`#FF9100`), ideas violet (`#9D4DFF`), homework yellow (`#FFD400`), impact red-pink (`#FF3D71`), shipped-plain mint (`#4DFFC3`). When you add a job,
give it a colour in the timeline overrides of `grafana/dashboards/agent-runs.json` (and in the agent colour map of
`tests/deploy/test_grafana_provisioning.py`). The coloured bar at the left of each log line is chosen by Grafana
from words it finds in the line (error, warn, info), not by the agent, and cannot be set per agent.

### If Loki history is lost

The log files are the source of truth (14 days). To rebuild Loki from them: stop Promtail, write its positions
file in the `promtailpositions` volume with offset `"0"` for every file in the log directory, start Promtail, then
run `POST /flush` on Loki (`wget --post-data= http://127.0.0.1:3100/flush` inside the Loki container) because
Loki only returns data older than three hours after it has been flushed to disk.

### Add another job

1. Make the job write `<prefix>-<YYYYMMDD-HHMMSS>.log` into the log directory with the same start and exit lines.
2. In `grafana/promtail.yaml` copy a scrape config, then change `job_name`, the `job` label, the `__path__`
   glob and the filename regex to the new prefix.
3. Add the prefix to the `find ... -mtime +14 -delete` cleanup in the cron script.

The dashboard picks the new `job` up automatically.

## Hub data: read-only database role

Grafana can also chart the data the hub itself stores. It never gets the application's database login; it
uses a separate role `grafana_ro` that can only read the view `grafana_records` (the `records` of the sources
`weather` (observed temperature and, for the Sun patch panel, the hourly direct sunlight forecast `sun_hours`), `todoist`, `electricity`, `server`, `fuel`, `library`, `github` (the `merged_pr` records without their titles), `garmin`, `instapaper`, `ynab` (budget aggregates, accounts and `transaction` rows reduced to id, date and deleted flag: no amount, category, payee or memo), `whats_on` (events; the Library events panel counts the `library` kind per branch), `checkin` (without its note text), `commute`, `claude_usage`, `storygraph` (books, no review text), `letterboxd` (films, no review text), `jellyfin` (shelf films and play state), `weather_forecast` (forecast snapshots and measured hours for the forecast report card) `runway` (days left per expirable) and `space_weather` (NOAA Kp index and forecast) and `spoken_brief` (nightly spoken-brief run time and MP3 size) and `ui_engagement` (weekly views and actions per web card) and `pencilled` (weekly count and minutes of pencilled blocks, never titles) and `vault` (plain-text life: nightly run with files written and total files, counts only) and `light` (estimated outdoor daylight minutes per week) and `streaming` (streaming radar: per watchlist film the Danish providers, my services and the day it became available) and `arr` (Sonarr and Radarr calendar, queue and health records) and `fjord` (DMI tide gauges: water level and water temperature per station) and `edition` (morning headlines: outlet, title, link and time, no bodies) and `folketing` (watched Danish Parliament bills and their stage changes: public titles, stage, next vote date, matched topics) and `simkl` (series lists, ratings and watched episodes) and `obsidian` (vault scan: note counts only, never titles or text; with the view `grafana_note_folder`: indexed notes per top-level folder, see the wiki page Source-Obsidian) and `nature` (bird counts per species and ISO week near home, plus the earlier-years baseline) and `climate` (yearly archive fetch: base years and day count) and `inflation` (Statistics Denmark PRIS01 monthly index and year-on-year change per mapped group) and `data_diet` (weekly table sizes in bytes and rows, payload bytes per source, nightly dump size and duration; counts only) and `agent_runs` (cron agent runs: agent, start, end and exit code, never log text) and `guest_mode` (guest-mode days: one row per local day and reason, never event titles) and `meter` (smart-meter use: daily kWh per local day and the tariff, subscription and fee snapshot; no meter id or token, see the wiki page Source-Meter) and `meals` (meal planner grocery pushes: kind and ISO week only, the item text is cut from the external id; see the wiki page Source-Meal-Planner) and `dark_launches` (optional features and the setting names they lack, never values; see `docs/dark-launches.md`) and `line` (home internet probes: target, ok, latency per minute, hourly rollups and the nightly download speed; see the wiki page Source-Line)) the table `source_status` and the metadata views `grafana_auth_*` and `grafana_whats_on_run_stat` (What's on drift sentinel run stats: adapter, time, event count, valid share, median days ahead) and `grafana_welfare_state` (welfare watch: current level and since when, nothing about the signals) and `grafana_tripwire` (tripwires: source, when set, fired or cancelled, never the rule text or predicate) and `grafana_capture` (drop box: kind, when shared and status, never the text, URL or app) and `grafana_claim` (errata: claim kind, subject day, outcome and detail, never the claim value) and `grafana_field_fill` (quiet failure sentinel: filled and total record counts per source field and day) and `grafana_novelty_snapshot` (rut detector: weekly novelty index, new and distinct counts per domain) and `grafana_mcp_exposure` (exposure ledger: reads per day, token and sensitivity, never tool names or argument hashes) and `grafana_wish_event` (wish log: when, kind, tool or search name, outcome and duration; never the search term) and `grafana_taste_decision` (taste ledger: outcome, theme tags and created/decided dates of idea issues, never titles, quotes or issue numbers; struck rows left out) and `grafana_ship_sample` (ship clock: daily agent closes, queue length, needs-human stall count and hour medians; counts only, no issue text) and `grafana_pruning_answer` (pruning review: the latest keep, mute or retire answer per source or screen and when; no issue numbers) and `grafana_papercut` (papercuts: when, screen, card, device and dismissed flag; never the note, the events or the build) and `grafana_papercut_cluster` (when a recurring cluster was filed as an issue; no key, no issue number) and `grafana_climate_normal` (normals: p10, median and p90 of the daily mean temperature per calendar day from the stored climate base years, not the single days) and `grafana_agent_ship_event` (agent yield: merged PR, closed and created issue events with time and needs-human flag; no numbers or text) and `grafana_retyped_pattern` (Retyped: status, count and first/last seen per repeated-instruction candidate; no fingerprint, quotes or drafts, see `docs/retyped.md`) and `grafana_agent_skip` (agent traffic light: when a cron agent skipped a tick, the agent, the level and a reason class memory, swap, deploy, running or budget; never the reason text, see the wiki page Agent-traffic-light) and `grafana_slow_drive` (slow drives from the nightly job: time, direction, minutes lost, cause kind and venue; no cause label, see `docs/slow-drive.md`) and `grafana_shipped` (Shipped log: PRs merged and sentences shown as counts per kind and time; no titles, sentences or links, see `docs/shipped-log.md`) and `grafana_purchase_verdict` (Worth it?: verdict, when answered and the budget category of the purchase; no transaction id, amount, date or payee) and `grafana_fact_confirmation` (facts ledger: registry key and when it was last confirmed; never the fact itself) and `grafana_shelf_trim_removal` (shelf trim: when a title was removed and the bytes it freed; never the key or title) and `grafana_box_pet_day` (box pet: the final mood and healthy flag per local day; never the cause line, see the wiki page Box-pet)  and `grafana_company_week` (company ledger: evenings with company and shared meals per week; no guest hashes, visit hours or device counts, see the wiki page Company-ledger) and `grafana_almanac_entry` (admin almanac: entry key, next date, last verified day and whether a verification task is open; no titles, URLs or task ids) and `grafana_series_answer` (dead series: the owner's keep, fortnightly or end answer and when; no series id or title, see the wiki page Dead-series) and `grafana_recipe` (meal planner: when a recipe was added and its servings; no name, ingredients or notes) and `grafana_meal_plan` (planned dinner dates and whether from a recipe; no free text) and `grafana_hub_task` (hub-made Todoist tasks: rule, state and times; no key or task id, see `docs/hub-tasks.md`) and `grafana_tap_event` (NFC taps: tag id and time, undone taps left out; no label or token, see `docs/tap-tags.md`) and `grafana_contrarian_pick` (contrarian film pick: month, where it was available, skip reason and the verdict with its time; no title, TMDB id or reason) and `grafana_triage_stop` (third-time stop card answers: the action shrink, drop, wait or move_anyway and when; no task id, see the wiki page Third-time-stop) and `unblock` (Unblock desk: weekly counts of open owner items, estimated minutes, oldest age and items closed via the desk; no titles or numbers, see `docs/unblock.md`) and `news` (breaking-news source: only its health panel is charted; see `docs/news-sources.md`) and `grafana_backlog_index` (backlog map: kind, fate and times of the indexed issues; no number, title or gist, see the wiki page Backlog-map) and `grafana_backlog_search` (when `search_backlog` was called over MCP and whether it worked; no token, argument hash or timing) and `grafana_context_read` (starting context: when a `hub://` MCP resource was read and whether it worked; no token, argument hash or timing, see the wiki page Starting-context) and `lumps` (lumpy-month look-ahead: one projection record per coming month with expected, low and high in kr; no categories or transactions, see the wiki page Lumpy-months) and `grafana_dark_launch` (dark launches: feature name, snapshot time, dark flag, days dark, regressed and parked flags; never the missing setting names, owner step or issue number, see `docs/dark-launches.md`) and `squeeze` (squeeze gauge: hourly memory pressure, swap and agent process counts and the daily Docker build cache size, through the `grafana_squeeze` view; numbers only, no container names, command lines or paths, see the wiki page Source-Squeeze) and `grafana_fresh_start_offer` (fresh start: offer kind, landmark kind, status, offered and resolved times and whether a restart was still alive after 4 weeks; never the goal or rhythm name, its id or the landmark label, see the wiki page Fresh-start) and `grafana_moot` (moot detector: signal, status and created and answered times of each suggestion; never the task id, title or reason, see `docs/moot.md`) and `grafana_ui_card_day` (web card usage: events per day, card and kind summed over devices; no device ids, see `docs/person-card.md`) and `grafana_stockpile` (rainy-day stockpile: when a watchlist film was added to Radarr after a tap, its estimated size and whether it was undone or kept; no title, TMDB id or Radarr id, see the wiki page Rainy-day-stockpile) and `grafana_standing_order` (standing orders: kind, verdict, the source a promise waits on, since when and last check; never the key, text, link or fire time, see `docs/standing-orders.md`) and `grafana_trip` (trip planner: created, start and end dates, status and packed and total packing items; never the name, destination, coordinates or note, see the wiki page Source-Trips) and `grafana_trip_booking` (booking kind and start time; never the title, reference or note) and `grafana_parcel` (parcels: status, registered, last event, ETA and delivered times and the archived flag; never the tracking number, label, carrier or status text, see the wiki page Source-Parcels) and `grafana_source_run` (run log for the data completeness panels: source, start, ok, record count, backfill flag; no error text). It has no access to `records`
itself, `oauth_token` or anything else. Create or update the role on the server (safe to run again; running it
with a new password changes the password):

```bash
read -rs GRAFANA_DB_PASSWORD && export GRAFANA_DB_PASSWORD
bash /opt/homeserver/deploy/grafana-db-reader.sh
```

The view's source list lives in `deploy/grafana-view.sql`. `deploy/deploy.sh` re-applies that file after every
healthy deploy (when the view already exists), so a new source's panels never show "No data" because the
database view was stale; a failure there only prints a warning. Add a new source to that list in the same PR as
its panel (`tests/deploy/test_grafana_provisioning.py` fails otherwise).

The script fails with a clear message when `GRAFANA_DB_PASSWORD` is empty. The password goes to Postgres through
stdin only, never as a command-line argument. Store the same value for Grafana with
`sudo bash /opt/homeserver/deploy/set-secret.sh GRAFANA_DB_PASSWORD`.

Grafana then has a second datasource "Hub data" (uid `hub-postgres`, provisioned from
`grafana/provisioning/datasources/hub-postgres.yaml`) that connects to `db:5432` as `grafana_ro`. The compose
stack passes `GRAFANA_DB_PASSWORD` and `POSTGRES_DB` to Grafana and refuses to start when `GRAFANA_DB_PASSWORD`
is not set in `.env`. The Loki datasource stays the default.

The provisioned dashboard "Hub data" (`grafana/dashboards/hub-data.json`, uid `hub-data`) uses only that datasource
and only `grafana_records` and `source_status`: temperature over time, the number of active Todoist tasks per
snapshot, the electricity spot price (empty until that source has data; the panel does not error) and a table of
the last success, attempt and error per source. Time-series panels follow the dashboard time range.

The panels are grouped into rows. Only "Overview" is open; the others are collapsed: "Home & weather",
"Money", "Health & habits", "Media & reading", "Travel & commute", "Planning & tasks",
"Agents & development", "Hub internals & security" and "No data yet" (panels that had nothing to show when
the rows were made). A new panel goes inside the row for its topic, not at the top level
(`tests/deploy/test_grafana_provisioning.py` fails otherwise). Move a panel out of "No data yet" once it has
data. Do not add a table that only repeats a source's last success and error; "Source freshness" already
lists every source.

## Retention

Loki keeps 14 days (`retention_period: 336h` in `grafana/loki.yaml`), which matches the `find -mtime +14`
cleanup of the log files, so old logs vanish from both at the same time.

## Backup

Grafana is fully provisioned from `grafana/provisioning/` and `grafana/dashboards/` (mounted read-only), so it
needs no backup: recreating the container restores everything. The logs themselves are a 14 day window of files
that exist on disk anyway; Loki's volume is not backed up either.

## Engine room page

`#/engine` (linked from the Admin page and the Sources row) shows what the hub is doing: a quiet
live feed from `/engine/events` (source runs, MCP calls, agent runs and merges; the last 100 rows,
new ones slide in), a lamp per source and the box vitals (free disk, memory, load) from
`/engine/lamps`, and the next scheduled run. It polls every 5 s, pauses while the tab is hidden,
and after 00:00 local time (until 06:00) it dims and polls every 15 s. `prefers-reduced-motion`
turns the slide-in off.

Privacy rule: rows carry only names, counts, durations and exit state, the name of the token used (never its value), never record contents or
tool arguments.
