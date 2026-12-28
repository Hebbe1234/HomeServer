# Impact map spike (#1743, part of #1648)

Question: can a test-to-code map tell the agents which tests a diff can touch, so they stop running the whole suite?

## Engine

`pytest-testmon` was not tried: the `coverage` route worked first time and gives a plain, inspectable map.
Engine: **coverage.py dynamic contexts** through pytest-cov, outside the project dependencies:

```
COVERAGE_FILE=.coverage-map uv run --with pytest-cov pytest -p no:cacheprovider \
    --cov=src/homeserver --cov-context=test
uv run --with coverage coverage json --show-contexts -o map.json
```

`map.json["files"][path]["contexts"][line]` is the list of `tests/...::name|run` contexts that executed that line.
Selection for a diff: the union of contexts for the changed lines (line level) or for the whole file (file level).

## Measurements (2026-12-27, master d569f8d, dev host)

| What | Value |
|---|---|
| Suite with contexts | 1148 s wall (4438 passed, 125 failed, see below) |
| Map on disk | 5 MB (`.coverage` sqlite); 359 MB as `coverage json --show-contexts` |
| Tests with at least one recorded line | 4266 in 443 test files, 514 source files |
| Async tests | recorded like the others |

The 125 failures are dev-host environment limits, not map problems: `pg_trgm` on the local pgserver is a stub (a scratch plugin skipped the trigram index, so tests that query it fail), `test_media_compose`, and date-dependent weekly-review tests.
Tests that fail still record their lines, but a map built from a green run is needed for the real nightly job.

## Sanity check on five recent merged diffs

Recall proxy: are the test files the commit itself added or changed among the selected files? ("Own hit" is x of y.)

| Commit | Src files | Own test files hit | File-level selection | Line-level selection |
|---|---|---|---|---|
| d569f8d homework mark | 2 | 1 of 3 | 28 tests / 7 files | 26 / 6 |
| ff40724 homework API | 8 | 4 of 4 | 1899 / 243 | 1042 / 147 |
| 428749e stockpile | 8 | 2 of 2 | 1111 / 176 | 1031 / 145 |
| 67cf32d moot | 7 | 2 of 2 | 1097 / 174 | 1035 / 145 |
| 9690572 person card | 4 | 1 of 1 | 1013 / 127 | 999 / 127 |

Findings:
- A leaf-only change is tight (about 26 tests, 0.6 % of the suite).
- Any diff touching `main.py`, `store/models.py`, `mcp/server.py` or `store/repo.py` selects about 1000 tests (~23 %), because the lines edited there (registration, model definitions) run at import time for most tests. Line level barely helps for those files.
- The two misses in d569f8d are tests of Grafana SQL views and other non-Python assets, which the Python map cannot see.
- This is a recall proxy, not a deliberate-break mutation test; the lines were mapped from the commit's diff onto the map built at HEAD, so older commits drift slightly.

## Verdict: GO, with rules

A ~75 % cut for typical diffs and ~99 % for leaf diffs is worth building, and a miss is detectable (compare with the full run, see #1745).

`unknown` (answer "run the full suite", exit 3) when any changed file:
- is not under `src/homeserver` or `web/` (e.g. `pyproject.toml`, `uv.lock`, `Dockerfile`, compose files, `.github`), or `tests/conftest.py` / `tests/helpers.py`;
- is a migration or a SQL/Grafana view/dashboard asset (not visible to the Python map; map these by explicit pattern to their test files instead);
- is a new file absent from the map, or the map is missing or older than the base commit by more than the allowed age.

Web changes (`web/**`) are not covered by this map; they get tsc, eslint and the touched vitest files.

Build the map nightly from a green run on a host with a real Postgres (pg_trgm), not the dev host.

## Nightly rebuild and miss detection (#1745)

`deploy/impact-map-build.sh` is the nightly job. Run it on the home server from the repo (for example from a systemd timer or cron entry; installing it is a human step):

```
STATE_DIR=~/.local/state/hub-impact deploy/impact-map-build.sh
```

What it does:
1. Runs the full suite with coverage contexts (the command from the Engine section) in batches of
   `BATCH_SIZE` test files (default 20) and times them. With `BUDGET_SECONDS` set, a run stops starting
   batches when the time is spent and the next run at the same commit carries on (check out
   `$STATE_DIR/parts/sha` first; another commit throws the parts away). No map is written until every batch
   is done.
2. Converts the coverage JSON into the map (`python -m homeserver.impact_tools build-map`) and writes it to `$STATE_DIR/map.json.new`, then renames it over `map.json`. If the run produces no coverage or the conversion fails, the old map stays and the script exits 1.
3. Before replacing the map, compares the failing test files of the full run with what the **old** map selected for the commits merged since the last build (`$STATE_DIR/last-sha`). A failing test file that no commit selected is a miss and is appended to `$STATE_DIR/impact-misses.jsonl` as `{at, commit, test, reason}`. A diff the map calls `unknown` counts as caught, because the agents run the full suite for it. The first build has no commit range, so nothing is audited.
4. Appends `{at, full_seconds, caught, missed}` to `$STATE_DIR/impact-runs.jsonl`.

Point the agents at the map with `HUB_IMPACT_MAP=$STATE_DIR/map.json`.

`hub impacted --stats` prints one line for the last 7 days: hit rate (caught / (caught + missed)), number of misses, and minutes saved per autopilot run. The savings figure is an approximation: the full-suite time of the last build minus the average autopilot run time from `/var/log/homeserver-agents/run-*.log` (override with `HUB_AGENT_LOG_DIR`), never below zero. State directory for the stats: `HUB_IMPACT_DIR` (default `~/.local/state/hub-impact`).

Tests: `bash tests/deploy/test_impact_map_build.sh` and `tests/test_impact_tools.py`.
