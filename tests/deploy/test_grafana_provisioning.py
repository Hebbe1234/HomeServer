"""Contract tests for the provisioned Grafana datasource and the agent-runs dashboard."""

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PROV = ROOT / "grafana" / "provisioning"
DASHBOARD = ROOT / "grafana" / "dashboards" / "agent-runs.json"
LOKI_UID = "loki-agent-logs"


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def _panels() -> list[dict]:
    return json.loads(DASHBOARD.read_text())["panels"]


def test_datasource_is_loki_with_the_fixed_uid() -> None:
    (ds,) = _yaml(PROV / "datasources" / "loki.yaml")["datasources"]
    assert ds["type"] == "loki"
    assert ds["uid"] == LOKI_UID
    assert ds["url"] == "http://loki:3100"
    assert ds["isDefault"] is True


def test_hub_postgres_datasource_is_read_only_with_the_password_from_the_environment() -> None:
    datasources = _yaml(PROV / "datasources" / "hub-postgres.yaml")["datasources"]
    (ds,) = datasources
    assert ds["type"] == "postgres"
    assert ds["uid"] == "hub-postgres"
    assert ds["url"] == "db:5432"
    assert ds["user"] == "grafana_ro"
    assert ds["database"] == "${POSTGRES_DB}"
    assert ds["editable"] is False
    assert not ds.get("isDefault")
    assert ds["jsonData"]["sslmode"] == "disable"
    # the password is never a literal in the repo
    assert ds["secureJsonData"]["password"] == "${GRAFANA_DB_PASSWORD}"  # noqa: S105


def test_loki_datasource_is_still_the_default() -> None:
    (ds,) = _yaml(PROV / "datasources" / "loki.yaml")["datasources"]
    assert ds["uid"] == LOKI_UID
    assert ds["isDefault"] is True


def test_grafana_passes_the_db_variables_from_the_environment() -> None:
    env = _yaml(ROOT / "compose.observability.yaml")["services"]["grafana"]["environment"]
    assert env["GRAFANA_DB_PASSWORD"] == "${GRAFANA_DB_PASSWORD:?set in .env}"  # noqa: S105
    assert env["POSTGRES_DB"] == "${POSTGRES_DB:?set in .env}"


def test_dashboard_provider_points_at_the_mounted_directory() -> None:
    (provider,) = _yaml(PROV / "dashboards" / "dashboards.yaml")["providers"]
    assert provider["type"] == "file"
    assert provider["options"]["path"] == "/var/lib/grafana/dashboards"


def test_dashboard_is_valid_json_with_a_stable_uid() -> None:
    data = json.loads(DASHBOARD.read_text())
    assert data["uid"] == "agent-runs"
    assert data["title"]


def test_dashboard_has_the_four_expected_panels() -> None:
    titles = {p["title"] for p in _panels()}
    assert titles == {
        "Run timeline per job (exit code)",
        "Latest summary per job",
        "Logs",
        "Runs and last-run age per job",
    }


def test_every_panel_uses_the_provisioned_datasource() -> None:
    for panel in _panels():
        assert panel["datasource"]["uid"] == LOKI_UID
        for target in panel["targets"]:
            assert target["datasource"]["uid"] == LOKI_UID


def test_every_loki_query_selects_on_the_job_label() -> None:
    exprs = [t["expr"] for p in _panels() for t in p["targets"]]
    assert exprs
    for expr in exprs:
        assert re.search(r"\{[^}]*\bjob(=|=~)", expr), expr


def test_dashboard_has_a_job_variable_and_free_text_search() -> None:
    data = json.loads(DASHBOARD.read_text())
    names = {v["name"] for v in data["templating"]["list"]}
    assert {"job", "search"} <= names


def test_grafana_mounts_provisioning_and_dashboards_read_only_and_sets_home() -> None:
    compose = _yaml(ROOT / "compose.observability.yaml")["services"]["grafana"]
    volumes = compose["volumes"]
    assert "./grafana/provisioning:/etc/grafana/provisioning:ro" in volumes
    assert "./grafana/dashboards:/var/lib/grafana/dashboards:ro" in volumes
    home = compose["environment"]["GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH"]
    assert home == "/var/lib/grafana/dashboards/agent-runs.json"


@pytest.mark.parametrize(
    "job",
    [
        "implementer",
        "breakdown",
        "janitor",
        "merger",
        "ideas",
        "homework",
        "impact",
        "shipped-plain",
    ],
)
def test_known_jobs_are_shipped(job: str) -> None:
    assert f"job: {job}" in (ROOT / "grafana" / "promtail.yaml").read_text()


def test_summary_tables_extract_labels_from_the_loki_log_frame() -> None:
    # Loki log frames keep labels in one `labels` field; `labelsToFields` only reads time-series
    # labels and leaves the tables empty (issue #314), so the tables must use `extractFields`.
    tables = [p for p in _panels() if p["type"] == "table"]
    assert len(tables) == 2
    for panel in tables:
        ids = [t["id"] for t in panel["transformations"]]
        assert "labelsToFields" not in ids
        assert ids[0] == "extractFields"
        assert panel["transformations"][0]["options"]["source"] == "labels"
        assert ids.index("sortBy") < ids.index("groupBy")


HUB_DASHBOARD = ROOT / "grafana" / "dashboards" / "hub-data.json"
HUB_UID = "hub-postgres"


def _hub_layout() -> list[dict]:
    return json.loads(HUB_DASHBOARD.read_text())["panels"]


def _hub_panels() -> list[dict]:
    """All charts and tables, including those inside collapsed rows."""
    found = []
    for panel in _hub_layout():
        if panel["type"] == "row":
            found.extend(panel.get("panels", []))
        else:
            found.append(panel)
    return found


HUB_ROWS = [
    "Overview",
    "Home & weather",
    "Money",
    "Health & habits",
    "Media & reading",
    "Travel & commute",
    "Planning & tasks",
    "Agents & development",
    "Hub internals & security",
    "No data yet",
]


def test_hub_dashboard_is_grouped_into_rows_with_only_the_overview_open() -> None:
    layout = _hub_layout()
    rows = [p for p in layout if p["type"] == "row"]
    assert [r["title"] for r in rows] == HUB_ROWS
    assert [r["collapsed"] for r in rows] == [False] + [True] * (len(HUB_ROWS) - 1)
    # Only the overview panels sit at the top level, between its row and the next one.
    assert layout[0] is not None and layout[0]["title"] == "Overview"
    end = layout.index(rows[1])
    assert [p["title"] for p in layout[1:end]] == [
        "Source freshness",
        "Server load",
        "Server memory and disk used (%)",
        "Backup age (minutes)",
        "Temperature (weather)",
        "Electricity price",
        "Active Todoist tasks",
    ]
    assert all(p["type"] == "row" for p in layout[end:])
    assert all(r["panels"] for r in rows[1:])
    ids = [p["id"] for p in rows] + [p["id"] for p in _hub_panels()]
    assert len(ids) == len(set(ids))


def test_no_hub_panel_only_repeats_the_source_freshness_table() -> None:
    # The news panel adds the time since the last success, so it is allowed.
    repeat = re.compile(
        r"SELECT (source, )?last_success, last_attempt, last_error\s+FROM source_status\b"
    )
    for panel in _hub_panels():
        if panel["title"] == "Source freshness":
            continue
        queries = [t["rawSql"] for t in panel["targets"]]
        assert not all(repeat.match(q.strip()) for q in queries), panel["title"]


def test_hub_dashboard_is_valid_json_with_a_unique_stable_uid() -> None:
    data = json.loads(HUB_DASHBOARD.read_text())
    assert data["uid"] == "hub-data"
    assert data["title"]
    other = json.loads(DASHBOARD.read_text())
    assert data["uid"] != other["uid"]
    assert data["title"] != other["title"]


def test_hub_dashboard_has_the_expected_panels() -> None:
    titles = {p["title"] for p in _hub_panels()}
    assert titles == {
        "Temperature (weather)",
        "Active Todoist tasks",
        "Electricity price",
        "Source freshness",
        "Cheapest hours (electricity)",
        "Fuel price (petrol)",
        "Server load",
        "Server memory and disk used (%)",
        "Backup age (minutes)",
        "Library loans (due soonest first)",
        "Library: books on loan and reserved",
        "Dev activity: open issues and ideas",
        "Cumulative PRs merged",
        "Garmin: activity distance (km)",
        "Garmin: sleep and resting heart rate",
        "Instapaper: bookmarks and source health",
        "YNAB: left to spend per day",
        "What's on: source health",
        "Network: source health",
        "Check-in: mood",
        "Check-in: energy",
        "Commute: travel time (min)",
        "Commute: delay (min)",
        "Claude usage: tokens per day",
        "Claude usage: tokens per day by model",
        "StoryGraph: books and source health",
        "Letterboxd: films watched per month",
        "Letterboxd: recent films",
        "Letterboxd: watchlist size",
        "Runway (days left)",
        "Letterboxd: average rating",
        "Jellyfin: films on the shelf",
        "Jellyfin: recently played",
        "Auth: failures in the last 10 minutes",
        "Auth: active sessions and machine tokens",
        "Auth: denied requests and failed sign-ins per hour",
        "Auth: access by origin",
        "Auth: machine tokens and last use",
        "What's on events per adapter per day",
        "What's on: drift status",
        "Forecast report card: temperature error per model (C)",
        "Space weather: Kp index",
        "Personal inflation: index and change vs last year",
        "Spoken brief: run time (s) and size (KB)",
        "Spoken brief: last success and source health",
        "Welfare: state",
        "UI engagement: views and actions per card",
        "Completeness: successful runs per source per day (%)",
        "Completeness: days healed by backfill",
        "Tripwires: set vs fired per week",
        "Pencilled: suggested blocks per week",
        "Plain-text life: files written per night",
        "Plain-text life: last run and last error",
        "Drop box: captures per week",
        "Mail capture: items per week",
        "Nature radar: sightings and species per week",
        "Light budget: estimated outdoor daylight minutes per week",
        "Errata: hit rate per claim kind per week",
        "Errata: latest misses",
        "Reliability: fill rate per source field",
        "Rut detector: novelty index per domain",
        "Streaming radar: films newly available per week",
        "Streaming radar: watchlist match and last run",
        "Arr calendar: arrived items per week",
        "Arr calendar: service health",
        "Fjord: water level (cm)",
        "Fjord: water temperature (C)",
        "Exposure: reads per sensitivity per day",
        "Edition: headlines per day",
        "News: last run and staleness",
        "Lumps: projected expensive months",
        "Wish log: events per outcome per day",
        "Taste ledger: idea outcomes per week",
        "Taste ledger: approval rate per theme",
        "Normals: temperature against the p10-p90 band",
        "Sun patch: sunny forecast minutes per day",
        "Library events: events per week by branch",
        "Data diet: heaviest tables (bytes)",
        "Data diet: records payload bytes per source",
        "Data diet: nightly dump size and duration",
        "Data diet: total database size (bytes)",
        "Ship clock: closed per day and queue length",
        "Ship clock: hours from issue to merge",
        "Pruning review: answers",
        "Facts ledger: days since last confirmed",
        "Admin almanac: days until next date and verification age",
        "Shelf trim: GB freed per week",
        "Dead series: answers",
        "Papercuts: logged per week by card",
        "Papercuts: clusters filed as issues",
        "Agent yield: runs per agent",
        "Agent yield: tokens per shipped item",
        "Slow drives: per week by cause kind",
        "Slow drives: minutes lost by venue",
        "Retyped: patterns by status",
        "Retyped: new patterns over time",
        "Meter: kWh per day against mean temperature",
        "Meter: latest charges snapshot",
        "Shipped log: PRs merged per week",
        "Shipped log: sentences shown per week",
        "Guest mode: days per month by reason",
        "YNAB: transactions per day",
        "YNAB: transactions last sync",
        "Subscriptions: detected series",
        "Subscriptions: monthly cost and last detection",
        "Simkl: series",
        "Simkl: episodes watched per month",
        "Parcels: by status",
        "Parcels: days from registered to delivered",
        "Line: latency per target",
        "Line: failure rate per target",
        "Line: nightly download speed",
        "Dark launches: optional features and what they lack",
        "Worth it?: verdicts per category",
        "Box pet: mood per day",
        "Box pet: streak length",
        "Company: evenings and shared meals per week",
        "Meals: recipes",
        "Unblock desk: open owner items per week",
        "Meals: planned dinners per week",
        "Meals: grocery pushes per week",
        "Media: titles by kind and last fetch",
        "Library: loan forecast verdicts",
        "Hub tasks: created, closed and snoozed per rule",
        "Taps: per tag and week",
        "Contrarian: verdicts per month",
        "Backlog map: index size by kind and fate",
        "Backlog map: rejected share",
        "Backlog map: last sync",
        "Backlog map: searches per day",
        "Starting context: reads per resource per day",
        "Third-time stop: answers per week",
        "Sealed evening: status and rating per month",
        "Agent skips: per day by agent",
        "Agent skips: per day by reason class",
        "Dark launches: entries dark over time",
        "Dark launches: longest dark in days",
        "Squeeze: memory pressure (PSI)",
        "Squeeze: swap used and agent processes",
        "Squeeze: Docker build cache against cap",
        "Stockpile: films added and undone per week",
        "Stockpile: GB added per week",
        "Idea autopsy: verdicts per epic",
        "Detour: places priced per day",
        "Detour: median extra minutes",
        "Folketing: stage changes per week",
        "Folketing: watched bills and last poll",
        "Fresh start: offers and answers per week",
        "Fresh start: restarts still alive after 4 weeks",
        "Moot: suggestions per week by signal",
        "Moot: answers by signal",
        "Person card: views per day",
        "Standing orders: verdict changes per week",
        "Standing orders: promises by verdict",
        "Standing orders: not armed now",
        "Homework desk: answers per week",
        "Homework desk: tasks labelled lektie",
        "Obsidian: notes indexed and last scan",
        "Obsidian: notes per top folder",
        "Trips: by status",
        "Trips: packing progress",
        "Trips: bookings by kind",
    }


def test_every_hub_panel_and_target_uses_the_hub_datasource() -> None:
    for panel in _hub_panels():
        assert panel["datasource"]["uid"] == HUB_UID
        assert panel["targets"]
        for target in panel["targets"]:
            assert target["datasource"]["uid"] == HUB_UID
            assert target["format"] in {"time_series", "table"}


READABLE = {
    "grafana_records",
    "source_status",
    "grafana_auth_events",
    "grafana_auth_tokens",
    "grafana_auth_sessions",
    "grafana_whats_on_run_stat",
    "grafana_welfare_state",
    "grafana_source_run",
    "grafana_tripwire",
    "grafana_capture",
    "grafana_claim",
    "grafana_field_fill",
    "grafana_novelty_snapshot",
    "grafana_mcp_exposure",
    "grafana_wish_event",
    "grafana_taste_decision",
    "grafana_climate_normal",
    "grafana_ship_sample",
    "grafana_pruning_answer",
    "grafana_papercut",
    "grafana_papercut_cluster",
    "grafana_agent_ship_event",
    "grafana_slow_drive",
    "grafana_retyped_pattern",
    "grafana_shipped",
    "grafana_purchase_verdict",
    "grafana_fact_confirmation",
    "grafana_shelf_trim_removal",
    "grafana_box_pet_day",
    "grafana_company_week",
    "grafana_almanac_entry",
    "grafana_series_answer",
    "grafana_recipe",
    "grafana_meal_plan",
    "grafana_hub_task",
    "grafana_tap_event",
    "grafana_contrarian_pick",
    "grafana_backlog_index",
    "grafana_backlog_search",
    "grafana_context_read",
    "grafana_triage_stop",
    "grafana_sealed_evening",
    "grafana_dark_launch",
    "grafana_squeeze",
    "grafana_stockpile",
    "grafana_standing_order",
    "grafana_fresh_start_offer",
    "grafana_agent_skip",
    "grafana_moot",
    "grafana_ui_card_day",
    "grafana_homework_answer",
    "grafana_parcel",
    "grafana_note_folder",
    "grafana_trip",
    "grafana_trip_booking",
}


def test_hub_queries_only_touch_the_readable_relations() -> None:
    sqls = [t["rawSql"] for p in _hub_panels() for t in p["targets"]]
    assert sqls
    for sql in sqls:
        relations = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_\.\"]+)", sql, flags=re.IGNORECASE)
        assert relations, sql
        assert set(relations) <= READABLE, sql


def test_hub_time_series_queries_use_the_time_filter_macro() -> None:
    for panel in _hub_panels():
        for target in panel["targets"]:
            if target["format"] == "time_series":
                sql = target["rawSql"]
                assert (
                    "$__timeFilter(observed_at)" in sql
                    or (
                        panel["title"].startswith(
                            (
                                "Auth:",
                                "What's on events",
                                "Shelf trim:",
                                "Backlog map:",
                                "Starting context:",
                            )
                        )
                        and "$__timeFilter(at)" in sql
                    )
                    or (
                        panel["title"].startswith(("Exposure:", "Person card:"))
                        and "$__timeFilter(day)" in sql
                    )
                    or (panel["title"].startswith("Meals:") and "$__timeFilter(" in sql)
                    or (panel["title"].startswith("Taps:") and "$__timeFilter(at)" in sql)
                    or (
                        panel["title"].startswith("Third-time stop:")
                        and "$__timeFilter(observed_at)" in sql
                    )
                    or (
                        panel["title"].startswith(("Contrarian:", "Sealed evening:", "Moot:"))
                        and "$__timeFilter(created_at)" in sql
                    )
                    or (
                        panel["title"].startswith("Hub tasks:")
                        and "$__timeFilter(created_at)" in sql
                    )
                    or (panel["title"].startswith("Box pet:") and "$__timeFilter(day)" in sql)
                    or (
                        panel["title"].startswith("Company:") and "$__timeFilter(week_start)" in sql
                    )
                    or (
                        panel["title"] == "YNAB: transactions per day"
                        and "$__timeFilter(day)" in sql
                    )
                    or (
                        panel["title"].startswith("Library events:")
                        and "$__timeFilter(start)" in sql
                    )
                    or (panel["title"].startswith("Wish log:") and "$__timeFilter(ts)" in sql)
                    or (
                        panel["title"].startswith("Retyped:") and "$__timeFilter(first_seen)" in sql
                    )
                    or (
                        panel["title"].startswith("Papercuts:")
                        and ("$__timeFilter(created_at)" in sql or "$__timeFilter(filed_at)" in sql)
                    )
                    or (
                        panel["title"].startswith("Ship clock:")
                        and "$__timeFilter(sample_date)" in sql
                    )
                    or (
                        panel["title"].startswith("Completeness:")
                        and "$__timeFilter(started_at)" in sql
                    )
                    or (
                        panel["title"].startswith(
                            ("Tripwires:", "Drop box:", "Mail capture:", "Taste ledger:")
                        )
                        and "$__timeFilter(created_at)" in sql
                    )
                    or (
                        panel["title"].startswith("Errata:")
                        and "$__timeFilter(subject_date)" in sql
                    )
                    or (panel["title"].startswith("Reliability:") and "$__timeFilter(day)" in sql)
                    or (
                        panel["title"].startswith("Rut detector:")
                        and "$__timeFilter(week_start)" in sql
                    )
                )
                assert "ORDER BY" in target["rawSql"].upper()


def test_hub_dashboard_has_the_todoist_count_and_electricity_queries() -> None:
    by_title = {p["title"]: p["targets"][0]["rawSql"] for p in _hub_panels()}
    assert "jsonb_array_length(payload->'tasks')" in by_title["Active Todoist tasks"]
    assert "kind = 'task_snapshot'" in by_title["Active Todoist tasks"]
    assert "source = 'electricity'" in by_title["Electricity price"]
    assert "source = 'weather'" in by_title["Temperature (weather)"]
    assert "last_success" in by_title["Source freshness"]
    assert "last_error" in by_title["Source freshness"]


def test_hub_dashboard_has_the_fuel_server_and_cheapest_hours_queries() -> None:
    by_title = {p["title"]: p["targets"][0]["rawSql"] for p in _hub_panels()}
    assert "source = 'fuel'" in by_title["Fuel price (petrol)"]
    assert "dkk_per_liter" in by_title["Fuel price (petrol)"]
    assert "source = 'server'" in by_title["Server load"]
    assert "load15" in by_title["Server load"]
    assert "available_bytes" in by_title["Server memory and disk used (%)"]
    assert "backup_age_minutes" in by_title["Backup age (minutes)"]
    assert "source = 'library'" in by_title["Library loans (due soonest first)"]
    assert "jsonb_array_length(payload->'loans')" in by_title["Library: books on loan and reserved"]
    dev_issues = by_title["Dev activity: open issues and ideas"]
    assert "source = 'github'" in dev_issues
    assert "payload->>'backlog'" in dev_issues
    assert "payload->>'ideas'" in dev_issues
    dev_merged = by_title["Cumulative PRs merged"]
    assert "source = 'github'" in dev_merged
    assert "payload->>'merged_total'" in dev_merged
    garmin_dist = by_title["Garmin: activity distance (km)"]
    assert "source = 'garmin'" in garmin_dist
    assert "kind = 'activity'" in garmin_dist
    assert "payload->>'distance_m'" in garmin_dist
    garmin_daily = by_title["Garmin: sleep and resting heart rate"]
    assert "source = 'garmin'" in garmin_daily
    assert "kind = 'daily_summary'" in garmin_daily
    assert "payload->>'resting_hr'" in garmin_daily
    assert "payload->>'sleep_seconds'" in garmin_daily
    instapaper = by_title["Instapaper: bookmarks and source health"]
    assert "source = 'instapaper'" in instapaper
    assert "kind = 'bookmark'" in instapaper
    assert "payload->>'gone'" in instapaper
    assert any("kind = 'archive_run'" in t["rawSql"] for p in _hub_panels() for t in p["targets"])
    assert "title" not in instapaper.lower().replace("last_attempt", "")
    ynab = by_title["YNAB: left to spend per day"]
    assert "source = 'ynab'" in ynab
    assert "kind = 'daily_total'" in ynab
    assert "payload->>'left_to_spend'" in ynab
    per_day = by_title["YNAB: transactions per day"]
    assert "source = 'ynab'" in per_day and "kind = 'transaction'" in per_day
    assert "payload->>'date'" in per_day and "amount" not in per_day
    last_sync = by_title["YNAB: transactions last sync"]
    assert "kind = 'transaction'" in last_sync and "max(observed_at)" in last_sync
    assert "amount" not in last_sync and "category" not in last_sync
    subs = by_title["Subscriptions: detected series"]
    assert "source = 'ynab'" in subs and "kind = 'subscription'" in subs
    assert "next_charge" not in subs and "price_history" not in subs
    whats_on = by_title["What's on: source health"]
    assert "source = 'whats_on'" in whats_on
    assert "payload" not in whats_on  # health only
    storygraph = by_title["StoryGraph: books and source health"]
    assert "source = 'storygraph'" in storygraph
    assert "title" not in storygraph.lower().replace("last_attempt", "")
    films = by_title["Letterboxd: films watched per month"]
    assert "source = 'letterboxd'" in films
    assert "kind = 'film_watch'" in films
    assert "count(DISTINCT external_id)" in films
    recent = by_title["Letterboxd: recent films"]
    assert "DISTINCT ON (external_id)" in recent
    assert "payload->>'title'" in recent
    assert "review" not in recent.lower()
    assert "payload->>'rating'" in by_title["Letterboxd: average rating"]
    jelly = by_title["Jellyfin: films on the shelf"]
    assert "source = 'jellyfin'" in jelly and "kind = 'film'" in jelly
    assert "payload->>'last_played'" in by_title["Jellyfin: recently played"]
    network = by_title["Network: source health"]
    assert "source = 'network'" in network
    assert "online" in network
    assert "kind = 'snapshot'" in network  # 15-minute snapshots of the connected-device count
    for private in ("hostname", "mac", "ip'", "name"):  # counts only, no device identity
        assert private not in network.replace("last_success", "").lower().replace(
            "source_status", ""
        )
    for title, field in (("Check-in: mood", "mood"), ("Check-in: energy", "energy")):
        checkin = by_title[title]
        assert "source = 'checkin'" in checkin
        assert f"payload->>'{field}'" in checkin
        assert "note" not in checkin.lower()  # the note text is never charted
    cheapest = by_title["Cheapest hours (electricity)"]
    assert "source = 'electricity'" in cheapest
    assert "observed_at >= date_trunc('hour', now())" in cheapest  # only hours still ahead
    assert "LIMIT" in cheapest.upper()


def test_hub_dashboard_is_picked_up_by_the_dashboards_provider() -> None:
    (provider,) = _yaml(PROV / "dashboards" / "dashboards.yaml")["providers"]
    assert HUB_DASHBOARD.parent == ROOT / "grafana" / "dashboards"
    assert provider["options"]["path"] == "/var/lib/grafana/dashboards"


def test_only_the_latest_summary_table_ignores_the_dashboard_time_range() -> None:
    # The latest summary must not vanish with the time picker (issue #323), but the run count is
    # "runs in the selected period" and follows it (issue #325).
    by_title = {p["title"]: p for p in _panels()}
    latest = by_title["Latest summary per job"]
    assert latest["timeFrom"] == "14d"  # the log retention, so every kept run counts
    assert latest["hideTimeOverride"] is True
    assert latest["targets"][0]["maxLines"] >= 1000
    runs = by_title["Runs and last-run age per job"]
    assert "timeFrom" not in runs
    assert "hideTimeOverride" not in runs


AGENT_COLOURS = {
    "implementer": "#00F0FF",
    "breakdown": "#FF2BD6",
    "janitor": "#B6FF00",
    "merger": "#FF9100",
    "ideas": "#9D4DFF",
    "homework": "#FFD400",
    "impact": "#FF3D71",
    "shipped-plain": "#4DFFC3",
}


def test_timeline_colour_depends_on_the_agent() -> None:
    import re

    timeline = next(p for p in _panels() if p["type"] == "timeseries")
    rules = []
    for override in timeline["fieldConfig"]["overrides"]:
        assert override["matcher"]["id"] == "byRegexp"
        colour = next(p["value"] for p in override["properties"] if p["id"] == "color")
        assert colour["mode"] == "fixed"
        rules.append((override["matcher"]["options"], colour["fixedColor"]))
    for job, colour in AGENT_COLOURS.items():
        for code in ("0", "1", "124"):  # every exit code of one agent shares the agent's colour
            hits = [c for pattern, c in rules if re.fullmatch(pattern, f"{job} exit {code}")]
            assert hits == [colour], f"{job} exit {code}"
    assert len(set(AGENT_COLOURS.values())) == len(AGENT_COLOURS)  # distinct per agent


def test_timeline_bars_are_wide_enough_to_see_the_colour() -> None:
    # The owner wants one bar per 15 minutes; a fixed interval keeps the bars aligned and equal.
    timeline = next(p for p in _panels() if p["type"] == "timeseries")
    assert timeline["interval"] == "15m"
    custom = timeline["fieldConfig"]["defaults"]["custom"]
    assert custom["drawStyle"] == "bars"
    assert custom["barWidthFactor"] >= 0.8
    assert custom["fillOpacity"] == 100


def test_a_bar_is_labelled_with_the_start_of_its_window() -> None:
    # count_over_time is stamped at the END of its window: an hourly run at 21:00 showed as 21:15.
    # The negative offset moves the stamp to the start, so the bar and tooltip say 21:00.
    timeline = next(p for p in _panels() if p["type"] == "timeseries")
    expr = timeline["targets"][0]["expr"]
    assert "[$__interval] offset -$__interval" in expr


def test_default_time_range_is_24_hours() -> None:
    dashboard = json.loads((ROOT / "grafana" / "dashboards" / "agent-runs.json").read_text())
    assert dashboard["time"] == {"from": "now-24h", "to": "now"}


def test_commute_panels_chart_minutes_per_direction() -> None:
    by_title = {p["title"]: p for p in _hub_panels()}
    for title, field in (
        ("Commute: travel time (min)", "travel_seconds"),
        ("Commute: delay (min)", "delay_seconds"),
    ):
        panel = by_title[title]
        assert panel["type"] == "timeseries"
        sql = panel["targets"][0]["rawSql"]
        assert "source = 'commute'" in sql
        assert f"payload->>'{field}'" in sql
        assert "/ 60" in sql
        assert "payload->>'direction'" in sql
        assert panel["fieldConfig"]["defaults"]["unit"] == "m"


def test_claude_usage_panels_chart_tokens_per_day_without_project_names() -> None:
    by_title = {p["title"]: p for p in _hub_panels()}
    per_day = by_title["Claude usage: tokens per day"]["targets"][0]["rawSql"]
    by_model = by_title["Claude usage: tokens per day by model"]["targets"][0]["rawSql"]
    for sql in (per_day, by_model):
        assert "source = 'claude_usage'" in sql
        assert "$__timeFilter(observed_at)" in sql
        assert "Europe/Copenhagen" in sql
        assert "project" not in sql
    for field in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
        assert f"payload->>'{field}'" in per_day
    assert "payload->>'model'" in by_model


VIEW_SQL = ROOT / "deploy" / "grafana-view.sql"


def _whitelisted_sources() -> set[str]:
    match = re.search(r"source IN \(([^)]*)\)", VIEW_SQL.read_text())
    assert match, "grafana-view.sql has no source whitelist"
    return set(re.findall(r"'([a-z_]+)'", match.group(1)))


def test_every_source_a_hub_panel_queries_is_in_the_view_whitelist() -> None:
    queried = set()
    for panel in _hub_panels():
        for target in panel["targets"]:
            queried |= set(re.findall(r"source\s*=\s*'([a-z_]+)'", target["rawSql"]))
    assert queried
    assert queried <= _whitelisted_sources(), queried - _whitelisted_sources()


AUTH_VIEWS = ROOT / "deploy" / "grafana-view.sql"


def _auth_panels() -> list[dict]:
    return [p for p in _hub_panels() if p["title"].startswith("Auth:")]


def test_auth_panels_cover_failures_origins_sessions_and_token_use() -> None:
    titles = " | ".join(p["title"] for p in _auth_panels())
    for needle in (
        "failures in the last 10 minutes",
        "per hour",
        "by origin",
        "active sessions",
        "last use",
    ):
        assert needle in titles, needle
    warning = next(p for p in _auth_panels() if "last 10 minutes" in p["title"])
    steps = warning["fieldConfig"]["defaults"]["thresholds"]["steps"]
    assert any(step["color"] == "red" for step in steps)


def test_auth_views_expose_metadata_only() -> None:
    sql = AUTH_VIEWS.read_text()
    for view in ("grafana_auth_events", "grafana_auth_tokens", "grafana_auth_sessions"):
        assert f"CREATE OR REPLACE VIEW {view}" in sql
    forbidden = ("secret_hash", "subject", "email", "SELECT *", "auth_session.id")
    auth_part = sql[sql.index("grafana_auth_events") : sql.index("grafana_whats_on_run_stat")]
    for word in forbidden:
        assert word not in auth_part, word
    # the session view must not expose the (hashed) session id either
    sessions_view = auth_part[auth_part.index("grafana_auth_sessions") :]
    assert " id" not in sessions_view.split("FROM")[0].replace("AS grafana_auth_sessions", "")


def test_auth_panels_never_query_secret_columns() -> None:
    for panel in _auth_panels():
        for target in panel["targets"]:
            sql = target["rawSql"]
            for word in ("secret_hash", "email", "subject"):
                assert word not in sql


def test_whats_on_drift_view_exposes_only_the_run_stats() -> None:
    sql = VIEW_SQL.read_text()
    assert "CREATE OR REPLACE VIEW grafana_whats_on_run_stat" in sql
    view = sql[sql.index("VIEW grafana_whats_on_run_stat") :]
    view = view.split(";")[0]
    assert "FROM whats_on_run_stat" in view
    assert "SELECT *" not in view
    for column in ("adapter", "at", "events", "valid_share", "median_span_days"):
        assert column in view


def test_whats_on_drift_panels_read_the_run_stat_view() -> None:
    by_title = {p["title"]: p for p in _hub_panels()}
    per_day = by_title["What's on events per adapter per day"]
    assert per_day["type"] == "timeseries"
    sql = per_day["targets"][0]["rawSql"]
    assert "grafana_whats_on_run_stat" in sql
    assert "$__timeFilter(at)" in sql
    assert "adapter" in sql
    status = by_title["What's on: drift status"]
    sqls = " ".join(t["rawSql"] for t in status["targets"])
    assert "grafana_whats_on_run_stat" in sqls
    assert "valid_share" in sqls
    assert "source_status" in sqls
    assert "source = 'whats_on'" in sqls


def test_hub_dashboard_has_the_forecast_report_card_query() -> None:
    by_title = {p["title"]: p["targets"][0]["rawSql"] for p in _hub_panels()}
    sql = by_title["Forecast report card: temperature error per model (C)"]
    assert "source = 'weather_forecast'" in sql
    assert "forecast_snapshot" in sql and "observed_hours" in sql
    assert "grafana_records" in sql
    assert "$__timeFilter(observed_at)" in sql


def test_runway_panel_charts_days_left_per_item() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Runway (days left)"]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'runway'" in sql
    assert "$__timeFilter(observed_at)" in sql
    assert "payload->>'days_left'" in sql
    assert "payload->>'name'" in sql
    assert panel["fieldConfig"]["defaults"]["unit"] == "d"


def test_space_weather_panel_charts_kp_including_the_forecast() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Space weather: Kp index"]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'space_weather'" in sql
    assert "grafana_records" in sql
    assert "payload->>'kp'" in sql
    assert "$__timeFilter(observed_at)" in sql


def test_inflation_panel_charts_yoy_per_group() -> None:
    panel = {p["title"]: p for p in _hub_panels()}[
        "Personal inflation: index and change vs last year"
    ]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'inflation'" in sql
    assert "grafana_records" in sql
    assert "payload->>'yoy_pct'" in sql
    assert "$__timeFilter(observed_at)" in sql


def test_spoken_brief_panels_chart_run_time_size_and_last_success() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    run = panels["Spoken brief: run time (s) and size (KB)"]["targets"][0]["rawSql"]
    assert "source = 'spoken_brief'" in run and "grafana_records" in run
    assert "payload->>'seconds'" in run and "payload->>'bytes'" in run
    assert "$__timeFilter(observed_at)" in run
    health = panels["Spoken brief: last success and source health"]["targets"][0]["rawSql"]
    assert "source_status" in health and "last_success" in health


def test_welfare_view_exposes_only_level_and_since() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_welfare_state") :].split(";")[0]
    assert "FROM welfare_state" in view
    assert "SELECT *" not in view
    assert "nudged_at" not in view and "snooze_until" not in view


def test_welfare_panel_reads_the_welfare_view() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Welfare: state"]
    assert panel["type"] == "stat"
    sql = panel["targets"][0]["rawSql"]
    assert "grafana_welfare_state" in sql and "level" in sql


def test_ui_engagement_panel_charts_views_and_actions_per_card() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["UI engagement: views and actions per card"]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'ui_engagement'" in sql and "kind = 'weekly'" in sql
    assert "grafana_records" in sql
    assert "views" in sql and "actions" in sql
    assert "LIMIT 1" in sql  # latest weekly record only
    assert "ui_engagement" in _whitelisted_sources()


def test_source_run_view_hides_the_error_text() -> None:
    sql = VIEW_SQL.read_text()
    assert "CREATE OR REPLACE VIEW grafana_source_run" in sql
    view = sql[sql.index("VIEW grafana_source_run") :].split(";")[0]
    assert "FROM source_run" in view
    assert "SELECT *" not in view
    assert "error" not in view
    for column in ("source", "started_at", "ok", "records", "backfill"):
        assert column in view
    assert "GRANT SELECT ON grafana_source_run TO grafana_ro" in sql


def test_completeness_panels_read_the_source_run_view() -> None:
    by_title = {p["title"]: p for p in _hub_panels()}
    pct = by_title["Completeness: successful runs per source per day (%)"]["targets"][0]["rawSql"]
    assert "FROM grafana_source_run" in pct
    assert "$__timeFilter(started_at)" in pct and "GROUP BY" in pct
    healed = by_title["Completeness: days healed by backfill"]["targets"][0]["rawSql"]
    assert "grafana_source_run" in healed and "backfill" in healed
    assert "$__timeFilter(started_at)" in healed


def test_tripwire_view_hides_the_rule_text_and_predicate() -> None:
    sql = VIEW_SQL.read_text()
    assert "CREATE OR REPLACE VIEW grafana_tripwire" in sql
    view = sql[sql.index("VIEW grafana_tripwire") :].split(";")[0]
    assert "FROM tripwire" in view
    assert "SELECT *" not in view
    assert "text" not in view and "predicate" not in view and "fired_value" not in view
    for column in ("created_at", "fired_at", "cancelled_at"):
        assert column in view
    assert "GRANT SELECT ON grafana_tripwire TO grafana_ro" in sql


def test_tripwire_panel_charts_open_versus_fired_per_week() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Tripwires: set vs fired per week"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_tripwire" in sql
    assert "date_trunc('week'" in sql and "fired_at" in sql and "created_at" in sql
    assert "$__timeFilter" in sql


def test_capture_view_exposes_no_content_columns() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_capture") :].split(";")[0]
    assert "FROM capture" in view
    assert "SELECT *" not in view
    # The one use of `app` is the boolean flag; the value itself is never selected.
    assert "(app = 'mail') AS via_mail" in view
    exposed = view.replace("(app = 'mail') AS via_mail", "")
    for hidden in ("text", "url", "app", "archive"):
        assert hidden not in exposed
    for column in ("kind", "created_at", "status", "via_mail"):
        assert column in view
    assert "GRANT SELECT ON grafana_capture TO grafana_ro" in sql


def test_drop_box_panel_charts_captures_per_week_and_status() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Drop box: captures per week"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_capture" in sql
    assert "date_trunc('week', created_at)" in sql and "status" in sql
    assert "$__timeFilter(created_at)" in sql


def test_mail_capture_panel_counts_mail_captures_per_week() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Mail capture: items per week"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_capture" in sql and "WHERE via_mail" in sql
    assert "date_trunc('week', created_at)" in sql and "$__timeFilter(created_at)" in sql


def test_pencilled_panel_reads_the_whitelisted_weekly_record() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Pencilled: suggested blocks per week"]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'pencilled'" in sql and "kind = 'weekly'" in sql
    assert "$__timeFilter(observed_at)" in sql
    assert "pencilled" in _whitelisted_sources()


def test_unblock_panel_reads_the_whitelisted_weekly_record_without_titles() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Unblock desk: open owner items per week"]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'unblock'" in sql and "kind = 'weekly'" in sql
    assert "FROM grafana_records" in sql and "$__timeFilter(observed_at)" in sql
    assert "title" not in sql
    assert "unblock" in _whitelisted_sources()


def test_nature_panels_chart_weekly_counts() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Nature radar: sightings and species per week"]["targets"][0]["rawSql"]
    assert "source = 'nature'" in weekly and "kind = 'species_week'" in weekly
    assert "grafana_records" in weekly and "$__timeFilter(observed_at)" in weekly
    assert "count" in weekly and "species" in weekly
    assert "nature" in _whitelisted_sources()


def test_plain_text_life_panels_read_the_whitelisted_vault_run_record() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    run = panels["Plain-text life: files written per night"]["targets"][0]["rawSql"]
    assert "source = 'vault'" in run and "kind = 'run'" in run and "grafana_records" in run
    assert "payload->>'written'" in run and "$__timeFilter(observed_at)" in run
    last = panels["Plain-text life: last run and last error"]["targets"]
    assert "source_status" in last[0]["rawSql"] and "last_error" in last[0]["rawSql"]
    assert "source = 'vault'" in last[1]["rawSql"]
    assert "vault" in _whitelisted_sources()


def test_light_panel_reads_the_whitelisted_weekly_record() -> None:
    panel = {p["title"]: p for p in _hub_panels()}[
        "Light budget: estimated outdoor daylight minutes per week"
    ]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'light'" in sql and "kind = 'weekly'" in sql
    assert "outdoor_daylight_minutes" in sql
    assert "$__timeFilter(observed_at)" in sql
    assert "light" in _whitelisted_sources()


def test_claim_view_exposes_only_the_grading_columns() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_claim") :].split(";")[0]
    assert "FROM claim" in view
    assert "SELECT *" not in view
    for hidden in ("value", "grader_key"):
        assert hidden not in view
    for column in ("kind", "subject_date", "outcome", "detail"):
        assert column in view
    assert "GRANT SELECT ON grafana_claim TO grafana_ro" in sql


def test_errata_panels_chart_hit_rate_and_list_latest_misses() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    rate = panels["Errata: hit rate per claim kind per week"]["targets"][0]
    assert rate["format"] == "time_series"
    assert "FROM grafana_claim" in rate["rawSql"] and "outcome" in rate["rawSql"]
    assert "date_trunc('week', subject_date)" in rate["rawSql"]
    assert "$__timeFilter(subject_date)" in rate["rawSql"] and "kind AS metric" in rate["rawSql"]
    misses = panels["Errata: latest misses"]["targets"][0]
    assert misses["format"] == "table"
    assert "FROM grafana_claim" in misses["rawSql"] and "outcome = 'miss'" in misses["rawSql"]
    assert "ORDER BY subject_date DESC" in misses["rawSql"]


def test_field_fill_view_exposes_only_counts_per_field_and_day() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_field_fill") :].split(";")[0]
    assert "FROM field_fill" in view
    assert "SELECT *" not in view
    for column in ("source", "field", "day", "filled", "total"):
        assert column in view
    assert "GRANT SELECT ON grafana_field_fill TO grafana_ro" in sql


def test_reliability_panel_charts_fill_rate_per_source_field_over_30_days() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Reliability: fill rate per source field"]
    assert panel["timeFrom"] == "30d"
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_field_fill" in sql and "filled" in sql and "total" in sql
    assert "source || '.' || field AS metric" in sql
    assert "$__timeFilter(day)" in sql and "ORDER BY" in sql


def test_novelty_view_exposes_only_the_weekly_numbers() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_novelty_snapshot") :].split(";")[0]
    assert "FROM novelty_snapshot" in view
    assert "SELECT *" not in view
    for column in ("week_start", "domain", '"index"', "new", "distinct"):
        assert column in view
    assert "GRANT SELECT ON grafana_novelty_snapshot TO grafana_ro" in sql


def test_rut_detector_panel_charts_the_index_per_domain_over_time() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Rut detector: novelty index per domain"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_novelty_snapshot" in sql and "domain AS metric" in sql
    assert '"index"' in sql and "$__timeFilter(week_start)" in sql and "ORDER BY" in sql


def test_streaming_radar_panels_chart_new_films_per_week_and_unmatched() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Streaming radar: films newly available per week"]["targets"][0]["rawSql"]
    assert "source = 'streaming'" in weekly and "kind = 'film_streaming'" in weekly
    assert "grafana_records" in weekly and "available_since" in weekly
    assert "date_trunc('week'" in weekly and "$__timeFilter(observed_at)" in weekly
    status = panels["Streaming radar: watchlist match and last run"]["targets"]
    assert "tmdb_id" in status[0]["rawSql"] and "unmatched" in status[0]["rawSql"]
    assert "source = 'streaming'" in status[0]["rawSql"]
    assert "source_status" in status[1]["rawSql"] and "source = 'streaming'" in status[1]["rawSql"]
    assert "streaming" in _whitelisted_sources()


def test_arr_panels_chart_arrivals_per_week_and_service_health() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Arr calendar: arrived items per week"]["targets"][0]["rawSql"]
    assert "source = 'arr'" in weekly and "kind = 'calendar'" in weekly
    assert "state' = 'arrived'" in weekly and "date_trunc('week', observed_at)" in weekly
    assert "payload->>'service' AS metric" in weekly and "$__timeFilter(observed_at)" in weekly
    health = panels["Arr calendar: service health"]["targets"]
    assert "kind = 'health'" in health[0]["rawSql"] and "DISTINCT ON" in health[0]["rawSql"]
    assert "source_status" in health[1]["rawSql"] and "source = 'arr'" in health[1]["rawSql"]
    assert "arr" in _whitelisted_sources()


def test_fjord_panels_chart_level_and_water_temperature() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    level = panels["Fjord: water level (cm)"]["targets"][0]["rawSql"]
    assert "source = 'fjord'" in level and "kind = 'observation'" in level
    assert "payload->>'parameter' = 'sea_reg'" in level and "payload->>'station' AS metric" in level
    assert "(payload->>'value')::float AS level_cm" in level
    assert "$__timeFilter(observed_at)" in level
    temp = panels["Fjord: water temperature (C)"]["targets"][0]["rawSql"]
    assert "source = 'fjord'" in temp and "payload->>'parameter' = 'tw'" in temp
    assert "$__timeFilter(observed_at)" in temp
    assert "fjord" in _whitelisted_sources()


def test_agent_yield_view_and_panels_expose_no_numbers_or_text() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_agent_ship_event") :].split(";")[0]
    assert "FROM agent_ship_event" in view and "SELECT *" not in view
    assert "number" not in view
    assert "GRANT SELECT ON grafana_agent_ship_event TO grafana_ro" in sql
    assert "agent_runs" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels()}
    runs = panels["Agent yield: runs per agent"]["targets"][0]
    assert runs["format"] == "time_series"
    assert "source = 'agent_runs'" in runs["rawSql"]
    assert "$__timeFilter(observed_at)" in runs["rawSql"]
    tokens = panels["Agent yield: tokens per shipped item"]["targets"][0]
    assert "FROM grafana_agent_ship_event" in tokens["rawSql"]
    assert "source = 'claude_usage'" in tokens["rawSql"]


def test_slow_drive_view_and_panels_query_only_the_whitelisted_view() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_slow_drive") :].split(";")[0]
    assert "kind = 'slow_drive'" in view and "SELECT *" not in view
    assert "cause_label" not in view  # event titles stay out; kind and venue are enough
    assert "GRANT SELECT ON grafana_slow_drive TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Slow drives: per week by cause kind"]["targets"][0]
    assert weekly["format"] == "time_series"
    assert "FROM grafana_slow_drive" in weekly["rawSql"]
    assert "cause_kind" in weekly["rawSql"]
    assert "$__timeFilter(observed_at)" in weekly["rawSql"]
    venue = panels["Slow drives: minutes lost by venue"]["targets"][0]
    assert "FROM grafana_slow_drive" in venue["rawSql"]
    assert "venue" in venue["rawSql"] and "minutes_lost" in venue["rawSql"]


def test_retyped_view_and_panels_expose_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_retyped_pattern") :].split(";")[0]
    assert "FROM retyped_pattern" in view and "SELECT *" not in view
    for forbidden in ("quotes", "draft_text", "fingerprint"):
        assert forbidden not in view
    assert "GRANT SELECT ON grafana_retyped_pattern TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title in ("Retyped: patterns by status", "Retyped: new patterns over time"):
        raw = panels[title]["targets"][0]["rawSql"]
        assert "FROM grafana_retyped_pattern" in raw
        assert "quotes" not in raw and "draft_text" not in raw
    over_time = panels["Retyped: new patterns over time"]["targets"][0]
    assert over_time["format"] == "time_series"
    assert "$__timeFilter(first_seen)" in over_time["rawSql"]


def test_grafana_views_over_prompt_tables_have_no_text_columns() -> None:
    """The Retyped view may only carry status, counts and times: no free text of any kind."""
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_retyped_pattern") :].split(";")[0]
    selected = view.split("SELECT", 1)[1].split("FROM", 1)[0]
    columns = {c.strip() for c in selected.split(",")}
    assert columns == {"status", "count", "first_seen", "last_seen"}


def test_exposure_view_is_aggregates_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_mcp_exposure") :].split(";")[0]
    assert "FROM mcp_call_daily" in view and "mcp_call " not in view
    assert "SELECT *" not in view
    for hidden in ("args_hash", "tool", "duration", "sources", "bytes", "rows"):
        assert hidden not in view
    for column in ("day", "token_name", "sensitivity", "calls"):
        assert column in view
    assert "GRANT SELECT ON grafana_mcp_exposure TO grafana_ro" in sql


def test_exposure_panel_charts_reads_per_sensitivity_over_time() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Exposure: reads per sensitivity per day"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_mcp_exposure" in sql
    assert "sensitivity" in sql and "sum(calls)" in sql
    assert "$__timeFilter(day)" in sql
    assert panel["targets"][0]["format"] == "time_series"


def test_edition_is_in_the_view_whitelist() -> None:
    assert "edition" in _whitelisted_sources()


def test_edition_panels_chart_headlines_per_day() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    heads = panels["Edition: headlines per day"]["targets"][0]["rawSql"]
    assert "source = 'edition'" in heads and "kind = 'headline'" in heads
    assert "payload->>'outlet' AS metric" in heads and "$__timeFilter(observed_at)" in heads
    assert "payload->>'title'" not in heads
    assert "edition" in _whitelisted_sources()


def test_news_is_in_the_view_whitelist_and_has_a_health_only_panel() -> None:
    assert "news" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels()}
    sql = panels["News: last run and staleness"]["targets"][0]["rawSql"]
    assert "source_status" in sql and "source = 'news'" in sql
    assert "grafana_records" not in sql and "payload" not in sql


def test_wish_view_hides_the_search_term() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_wish_event") :].split(";")[0]
    assert "FROM wish_event" in view and "SELECT *" not in view
    assert "term" not in view
    for column in ("ts", "kind", "name", "outcome", "duration_ms"):
        assert column in view
    assert "GRANT SELECT ON grafana_wish_event TO grafana_ro" in sql
    assert not re.search(r"GRANT[^;]*\bON wish_event\b", sql)


def test_wish_panel_charts_events_per_outcome_per_day() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Wish log: events per outcome per day"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_wish_event" in sql and "outcome" in sql and "term" not in sql
    assert "$__timeFilter(ts)" in sql
    assert panel["targets"][0]["format"] == "time_series"


def test_taste_view_exposes_no_free_text_and_skips_struck_rows() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_taste_decision") :].split(";")[0]
    assert "FROM taste_decision" in view and "NOT struck" in view
    assert "SELECT *" not in view
    for column in ("outcome", "themes", "created_at", "decided_at"):
        assert column in view
    for hidden in ("title", "owner_quote", "issue_number"):
        assert hidden not in view
    assert "GRANT SELECT ON grafana_taste_decision TO grafana_ro" in sql


def test_taste_panels_chart_outcomes_per_week_and_approval_rate_per_theme() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Taste ledger: idea outcomes per week"]["targets"][0]["rawSql"]
    assert "FROM grafana_taste_decision" in weekly and "outcome AS metric" in weekly
    assert "date_trunc('week'" in weekly and "$__timeFilter(" in weekly and "ORDER BY" in weekly
    rate = panels["Taste ledger: approval rate per theme"]["targets"][0]
    assert rate["format"] == "table"
    assert "FROM grafana_taste_decision" in rate["rawSql"] and "unnest(" in rate["rawSql"]
    assert "approved" in rate["rawSql"] and "rejected" in rate["rawSql"]


def test_climate_view_exposes_only_the_percentile_band() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_climate_normal") :].split(";")[0]
    assert "JOIN climate_daily" in view and "SELECT *" not in view
    assert "percentile_cont" in view
    for column in ("month_day", "p10", "p50", "p90"):
        assert column in view
    assert "GRANT SELECT ON grafana_climate_normal TO grafana_ro" in sql
    assert not re.search(r"GRANT[^;]*\bON climate_daily\b", sql)


def test_normals_panels_chart_temperature_against_the_band() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    band = panels["Normals: temperature against the p10-p90 band"]["targets"][0]
    assert band["format"] == "time_series"
    assert "grafana_climate_normal" in band["rawSql"] and "source = 'weather'" in band["rawSql"]
    assert "$__timeFilter(" in band["rawSql"]
    for series in ("p10", "p90", "observed"):
        assert series in band["rawSql"]


def test_sun_patch_panel_charts_sunny_minutes_per_day_from_weather_records() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Sun patch: sunny forecast minutes per day"]
    target = panel["targets"][0]
    sql = target["rawSql"]
    assert target["format"] == "time_series"
    assert "FROM grafana_records" in sql and "source = 'weather'" in sql
    assert "sun_hours" in sql and "dni" in sql and "120" in sql
    assert "DISTINCT ON" in sql and "$__timeFilter(" in sql and "ORDER BY" in sql
    assert "weather" in _whitelisted_sources()


def test_library_events_panel_charts_events_per_week_by_branch() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Library events: events per week by branch"]
    target = panel["targets"][0]
    sql = target["rawSql"]
    assert target["format"] == "time_series"
    assert "FROM grafana_records" in sql and "source = 'whats_on'" in sql
    assert "'library'" in sql and "branch" in sql and "date_trunc('week'" in sql
    assert "$__timeFilter(start)" in sql and "ORDER BY" in sql
    assert "title" not in sql  # counts per branch only
    assert {"whats_on"} <= _whitelisted_sources()


def test_data_diet_panels_chart_sizes_only() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    for title, kind in (
        ("Data diet: heaviest tables (bytes)", "db_size_sample"),
        ("Data diet: records payload bytes per source", "records_source_sample"),
        ("Data diet: nightly dump size and duration", "backup_size_sample"),
        ("Data diet: total database size (bytes)", "db_size_sample"),
    ):
        target = panels[title]["targets"][0]
        sql = target["rawSql"]
        assert target["format"] == "time_series"
        assert "FROM grafana_records" in sql and "source = 'data_diet'" in sql
        assert f"kind = '{kind}'" in sql
        assert "$__timeFilter(observed_at)" in sql
    assert {"data_diet"} <= _whitelisted_sources()


def test_ship_clock_view_and_panels_chart_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_ship_sample") :].split(";")[0]
    assert "FROM ship_sample" in view and "SELECT *" not in view
    assert "GRANT SELECT ON grafana_ship_sample TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title in (
        "Ship clock: closed per day and queue length",
        "Ship clock: hours from issue to merge",
    ):
        target = panels[title]["targets"][0]
        assert target["format"] == "time_series"
        assert "FROM grafana_ship_sample" in target["rawSql"]
        assert "$__timeFilter(sample_date)" in target["rawSql"]


def test_pruning_answers_view_and_panel_leave_out_the_issue_number() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_pruning_answer") :].split(";")[0]
    assert "FROM pruning_answer" in view and "SELECT *" not in view
    assert "issue_number" not in view
    assert "GRANT SELECT ON grafana_pruning_answer TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Pruning review: answers"]["targets"][0]
    assert "FROM grafana_pruning_answer" in target["rawSql"]
    assert "$__timeFilter(answered_at)" in target["rawSql"]


def test_papercut_views_and_panels_never_expose_the_note() -> None:
    sql = VIEW_SQL.read_text()
    views = (
        ("grafana_papercut", "papercut"),
        ("grafana_papercut_cluster", "papercut_cluster"),
    )
    for name, source in views:
        view = sql[sql.index(f"VIEW {name} AS") :].split(";")[0]
        assert f"FROM {source}" in view and "SELECT *" not in view
        assert "text" not in view and "events" not in view
    assert "GRANT SELECT ON grafana_papercut, grafana_papercut_cluster TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title, view_name in (
        ("Papercuts: logged per week by card", "grafana_papercut"),
        ("Papercuts: clusters filed as issues", "grafana_papercut_cluster"),
    ):
        target = panels[title]["targets"][0]
        assert target["format"] == "time_series"
        assert f"FROM {view_name}" in target["rawSql"]


def test_guest_mode_panel_counts_days_per_reason_from_the_whitelisted_source() -> None:
    assert "guest_mode" in _whitelisted_sources()
    panel = {p["title"]: p for p in _hub_panels()}["Guest mode: days per month by reason"]
    target = panel["targets"][0]
    assert target["format"] == "time_series"
    sql = target["rawSql"]
    assert "FROM grafana_records" in sql
    assert "source = 'guest_mode' AND kind = 'guest_day'" in sql
    assert "payload->>'reason'" in sql and "date_trunc('month'" in sql
    assert "$__timeFilter(observed_at)" in sql
    assert "title" not in sql and "summary" not in sql


def test_meter_panels_use_the_whitelisted_source_and_no_identifiers() -> None:
    assert "meter" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels()}
    use = panels["Meter: kWh per day against mean temperature"]["targets"][0]
    assert use["format"] == "time_series"
    sql = use["rawSql"]
    assert "m.source = 'meter' AND m.kind = 'meter_day'" in sql
    assert "total_kwh" in sql and "temperature_c" in sql and "$__timeFilter(observed_at)" in sql
    charges = panels["Meter: latest charges snapshot"]["targets"][0]["rawSql"]
    assert "source = 'meter' AND kind = 'meter_charges'" in charges
    for text in (sql, charges):
        assert "metering_point" not in text and "refresh_token" not in text


def test_line_panels_use_the_whitelisted_source_and_the_time_filter() -> None:
    assert "line" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels() if p["title"].startswith("Line: ")}
    assert len(panels) == 3
    for panel in panels.values():
        sql = panel["targets"][0]["rawSql"]
        assert panel["targets"][0]["format"] == "time_series"
        assert "FROM grafana_records" in sql and "source = 'line'" in sql
        assert "$__timeFilter(observed_at)" in sql
    assert "'latency_ms'" in panels["Line: latency per target"]["targets"][0]["rawSql"]
    assert "kind = 'download'" in panels["Line: nightly download speed"]["targets"][0]["rawSql"]


def test_shipped_view_and_panels_expose_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_shipped") :].split(";")[0]
    assert "merged_pr" in view and "shipped_week" in view and "SELECT *" not in view
    for banned in ("title", "author", "labels", "sentence", "link"):
        assert banned not in view.replace("sentences", "")
    assert "GRANT SELECT ON grafana_shipped TO grafana_ro" in sql
    # the general view keeps merged PR titles out too
    assert "kind = 'merged_pr' THEN payload - 'title'" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title, kind in (
        ("Shipped log: PRs merged per week", "merged_pr"),
        ("Shipped log: sentences shown per week", "shipped_week"),
    ):
        target = panels[title]["targets"][0]
        assert target["format"] == "time_series"
        assert "FROM grafana_shipped" in target["rawSql"]
        assert f"kind = '{kind}'" in target["rawSql"]
        assert "$__timeFilter(observed_at)" in target["rawSql"]


def test_purchase_verdict_view_and_panel_expose_counts_per_category_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_purchase_verdict") :].split(";")[0]
    assert "FROM purchase_verdict" in view and "SELECT *" not in view
    select_list = view.split("FROM purchase_verdict")[0]
    for banned in ("amount", "payee", "memo", "transaction_id", "date"):
        assert banned not in select_list
    assert "GRANT SELECT ON grafana_purchase_verdict TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Worth it?: verdicts per category"]["targets"][
        0
    ]
    assert "FROM grafana_purchase_verdict" in target["rawSql"]
    assert "$__timeFilter(answered_at)" in target["rawSql"]


def test_facts_ledger_view_and_panel_show_keys_and_times_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_fact_confirmation") :].split(";")[0]
    assert "FROM fact_confirmation" in view and "SELECT *" not in view
    assert "GRANT SELECT ON grafana_fact_confirmation TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Facts ledger: days since last confirmed"][
        "targets"
    ][0]
    assert "FROM grafana_fact_confirmation" in target["rawSql"]


def test_shelf_trim_view_and_panel_show_times_and_bytes_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_shelf_trim_removal") :].split(";")[0]
    assert "FROM shelf_trim_decision" in view and "SELECT *" not in view
    assert "title" not in view.lower().replace("shelf_trim", "") and "key" not in view
    assert "GRANT SELECT ON grafana_shelf_trim_removal TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Shelf trim: GB freed per week"]["targets"][0]
    assert "FROM grafana_shelf_trim_removal" in target["rawSql"]
    assert "$__timeFilter(at)" in target["rawSql"]


def test_box_pet_view_and_panels_show_mood_and_health_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_box_pet_day") :].split(";")[0]
    assert "FROM box_pet_day" in view and "SELECT *" not in view
    assert "cause" not in view.replace("-- Box pet", "")
    assert "GRANT SELECT ON grafana_box_pet_day TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title in ("Box pet: mood per day", "Box pet: streak length"):
        raw = panels[title]["targets"][0]["rawSql"]
        assert "FROM grafana_box_pet_day" in raw
        assert "cause" not in raw
        assert "$__timeFilter(day)" in raw
    assert panels["Box pet: mood per day"]["type"] == "state-timeline"


def test_company_view_and_panel_expose_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_company_week") :].split(";")[0]
    assert "FROM company_week" in view and "SELECT *" not in view
    assert "hash" not in view.lower().replace("-- ", "")
    assert "company_day" not in view
    assert "GRANT SELECT ON grafana_company_week TO grafana_ro" in sql
    panel = {p["title"]: p for p in _hub_panels()}["Company: evenings and shared meals per week"]
    raw = panel["targets"][0]["rawSql"]
    assert "FROM grafana_company_week" in raw and "median" in raw
    assert "hash" not in raw and "company_day" not in raw


def test_almanac_view_and_panel_show_keys_dates_and_a_flag_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_almanac_entry") :].split(";")[0]
    assert "FROM almanac_status" in view and "SELECT *" not in view
    assert "task_id" not in view and "title" not in view
    assert "GRANT SELECT ON grafana_almanac_entry TO grafana_ro" in sql
    title = "Admin almanac: days until next date and verification age"
    target = {p["title"]: p for p in _hub_panels()}[title]["targets"][0]
    assert "FROM grafana_almanac_entry" in target["rawSql"]


def test_dead_series_view_and_panel_show_answers_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_series_answer") :].split(";")[0]
    assert "FROM series_answer" in view and "series_id" not in view and "SELECT *" not in view
    assert "GRANT SELECT ON grafana_series_answer TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Dead series: answers"]["targets"][0]
    assert "FROM grafana_series_answer" in target["rawSql"]
    assert "$__timeFilter(answered_at)" in target["rawSql"]


def test_meals_views_and_panels_show_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    for name, table in (("grafana_recipe", "recipe"), ("grafana_meal_plan", "meal_plan")):
        view = sql[sql.index(f"VIEW {name}") :].split(";")[0]
        assert f"FROM {table}" in view and "SELECT *" not in view
        assert "notes" not in view and "ingredients" not in view and "free_text" not in view
        assert "name" not in view.replace(f"VIEW {name}", "")
    assert "GRANT SELECT ON grafana_recipe, grafana_meal_plan TO grafana_ro" in sql
    assert "'meals'" in _whitelisted_sources() or "meals" in _whitelisted_sources()
    assert "split_part(external_id, '|', 1)" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    recipes = panels["Meals: recipes"]["targets"][0]["rawSql"]
    plan = panels["Meals: planned dinners per week"]["targets"][0]["rawSql"]
    push = panels["Meals: grocery pushes per week"]["targets"][0]["rawSql"]
    assert "FROM grafana_recipe" in recipes and "$__timeFilter(created_at)" in recipes
    assert "FROM grafana_meal_plan" in plan and "$__timeFilter(day)" in plan
    assert "FROM grafana_records" in push and "source = 'meals'" in push
    assert "$__timeFilter(observed_at)" in push


def test_media_panel_counts_titles_without_reading_them() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Media: titles by kind and last fetch"]
    sql = panel["targets"][0]["rawSql"]
    assert "FROM grafana_records" in sql and "source = 'jellyfin' AND kind = 'media'" in sql
    assert "title" not in sql and "overview" not in sql


def test_loan_forecast_panel_counts_verdicts_from_library_and_storygraph() -> None:
    panel = {p["title"]: p for p in _hub_panels()}["Library: loan forecast verdicts"]
    sql = panel["targets"][0]["rawSql"]
    assert "source = 'library'" in sql and "source = 'storygraph'" in sql
    assert all(v in sql for v in ("'on_pace'", "'behind'", "'unknown'"))
    assert "FROM grafana_records" in sql


def test_hub_task_view_and_panel_show_rule_and_state_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_hub_task") :].split(";")[0]
    assert "FROM hub_task" in view and "SELECT *" not in view
    assert "split_part(key, ':', 1)" in view  # the rule, never the key (it holds loan ids)
    assert "todoist_task_id" not in view
    assert "GRANT SELECT ON grafana_hub_task TO grafana_ro" in sql
    title = "Hub tasks: created, closed and snoozed per rule"
    target = {p["title"]: p for p in _hub_panels()}[title]["targets"][0]
    assert "FROM grafana_hub_task" in target["rawSql"]


def test_tap_event_view_and_panel_show_tag_id_and_time_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_tap_event") :].split(";")[0]
    assert "FROM tap_event" in view and "SELECT *" not in view
    assert "undone_at IS NULL" in view  # an undone tap does not count
    assert "label" not in view and "token" not in view and "ack_key" not in view
    assert "GRANT SELECT ON grafana_tap_event TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Taps: per tag and week"]["targets"][0]
    assert "FROM grafana_tap_event" in target["rawSql"]
    assert "$__timeFilter(at)" in target["rawSql"]


def test_contrarian_view_and_panel_hide_titles() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_contrarian_pick") :].split(";")[0]
    assert "FROM contrarian_pick" in view and "SELECT *" not in view
    columns = view.split("SELECT", 1)[1].split("FROM")[0]
    for hidden in ("title", "tmdb_id", "reason", "poster"):
        assert re.search(rf"\b{hidden}\b", columns) is None
    assert "GRANT SELECT ON grafana_contrarian_pick TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Contrarian: verdicts per month"]["targets"][0]
    assert "FROM grafana_contrarian_pick" in target["rawSql"]
    assert "$__timeFilter(created_at)" in target["rawSql"]


def test_sealed_evening_view_and_panel_hide_the_event() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_sealed_evening") :].split(";")[0]
    assert "FROM sealed_evening" in view and "SELECT *" not in view
    columns = view.split("SELECT", 1)[1].split("FROM")[0]
    for hidden in ("title", "venue", "url", "price", "alternatives", "reasons"):
        assert re.search(rf"\b{hidden}\b", columns) is None
    assert "GRANT SELECT ON grafana_sealed_evening TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Sealed evening: status and rating per month"][
        "targets"
    ][0]
    assert "FROM grafana_sealed_evening" in target["rawSql"]
    assert "$__timeFilter(created_at)" in target["rawSql"]


def test_backlog_views_and_panels_hide_text() -> None:
    sql = VIEW_SQL.read_text()
    for name, source in (
        ("grafana_backlog_index", "FROM backlog_index"),
        ("grafana_backlog_search", "FROM mcp_call"),
    ):
        view = sql[sql.index(f"VIEW {name}") :].split(";")[0]
        assert source in view and "SELECT *" not in view
        columns = view.split("SELECT", 1)[1].split("FROM")[0]
        for hidden in ("title", "gist", "number", "args_hash", "token_name"):
            assert re.search(rf"\b{hidden}\b", columns) is None
        assert f"GRANT SELECT ON {name} TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title, view in (
        ("Backlog map: index size by kind and fate", "grafana_backlog_index"),
        ("Backlog map: rejected share", "grafana_backlog_index"),
        ("Backlog map: last sync", "grafana_backlog_index"),
        ("Backlog map: searches per day", "grafana_backlog_search"),
    ):
        assert f"FROM {view}" in panels[title]["targets"][0]["rawSql"]
    assert "$__timeFilter(at)" in panels["Backlog map: searches per day"]["targets"][0]["rawSql"]


def test_triage_stop_view_and_panel_show_the_action_and_time_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_triage_stop") :].split(";")[0]
    assert "FROM records" in view and "SELECT *" not in view
    assert "triage_action" in view
    columns = view.split("SELECT", 1)[1].split("FROM")[0]
    for hidden in ("task_id", "from", "to"):
        assert re.search(rf"\b{hidden}\b", columns) is None
    assert "GRANT SELECT ON grafana_triage_stop TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Third-time stop: answers per week"]["targets"][
        0
    ]
    assert "FROM grafana_triage_stop" in target["rawSql"]
    assert "$__timeFilter(observed_at)" in target["rawSql"]


def test_lumps_projection_is_whitelisted_and_charted_without_categories() -> None:
    assert "lumps" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels()}
    target = panels["Lumps: projected expensive months"]["targets"][0]
    sql = target["rawSql"]
    assert target["format"] == "table"
    assert "FROM grafana_records" in sql
    assert "source = 'lumps'" in sql and "kind = 'projection'" in sql
    for column in ("month", "expected", "low", "high"):
        assert f"payload->>'{column}'" in sql
    assert "category" not in sql


def test_dark_launches_panel_reads_the_latest_snapshot_per_feature() -> None:
    panels = {p["title"]: p for p in _hub_panels()}
    sql = panels["Dark launches: optional features and what they lack"]["targets"][0]["rawSql"]
    assert "source = 'dark_launches'" in sql and "kind = 'snapshot'" in sql
    assert "DISTINCT ON" in sql and "dark_days" in sql and "missing" in sql
    assert "dark_launches" in _whitelisted_sources()


def test_agent_skip_view_and_panels_expose_no_reason_text() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_agent_skip") :].split(";")[0]
    assert "kind = 'agent_skip'" in view and "SELECT *" not in view
    assert "'reason'" not in view
    assert "GRANT SELECT ON grafana_agent_skip TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    by_agent = panels["Agent skips: per day by agent"]["targets"][0]
    by_reason = panels["Agent skips: per day by reason class"]["targets"][0]
    for target in (by_agent, by_reason):
        assert target["format"] == "time_series"
        assert "FROM grafana_agent_skip" in target["rawSql"]
        assert "$__timeFilter(observed_at)" in target["rawSql"]
    assert "agent" in by_agent["rawSql"] and "reason_class" in by_reason["rawSql"]


def test_dark_launch_view_and_panels_read_the_view_without_setting_names() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_dark_launch") :].split(";")[0]
    assert "source = 'dark_launches'" in view and "SELECT *" not in view
    for banned in ("missing", "owner_step", "issue", "payload,"):
        assert banned not in view
    assert "GRANT SELECT ON grafana_dark_launch TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    over_time = panels["Dark launches: entries dark over time"]["targets"][0]
    longest = panels["Dark launches: longest dark in days"]["targets"][0]
    for target in (over_time, longest):
        assert target["format"] == "time_series"
        assert "FROM grafana_dark_launch" in target["rawSql"]
        assert "$__timeFilter(observed_at)" in target["rawSql"]
        assert "NOT parked" in target["rawSql"]
    assert "count(" in over_time["rawSql"] and "max(dark_days)" in longest["rawSql"]


def test_squeeze_view_and_panels_expose_numbers_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_squeeze") :].split("DO $$")[0]
    view = "\n".join(line for line in view.splitlines() if not line.lstrip().startswith("--"))
    assert "source = 'squeeze'" in view and "SELECT *" not in view
    for banned in ("containers", "name", "command", "path", "payload,"):
        assert banned not in view.replace("grafana_squeeze", "")
    assert "GRANT SELECT ON grafana_squeeze TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels() if p["title"].startswith("Squeeze:")}
    assert len(panels) == 3
    for panel in panels.values():
        target = panel["targets"][0]
        assert target["format"] == "time_series"
        assert "FROM grafana_squeeze" in target["rawSql"]
        assert "$__timeFilter(observed_at)" in target["rawSql"]
    assert (
        "swap_used_pct" in panels["Squeeze: swap used and agent processes"]["targets"][0]["rawSql"]
    )
    assert (
        "10000000000" in panels["Squeeze: Docker build cache against cap"]["targets"][0]["rawSql"]
    )


def test_autopsy_is_whitelisted_and_its_panel_shows_verdict_counts_only() -> None:
    assert "autopsy" in _whitelisted_sources()
    sql = VIEW_SQL.read_text()
    assert "source = 'autopsy' THEN payload - 'title' - 'keys'" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    raw = panels["Idea autopsy: verdicts per epic"]["targets"][0]["rawSql"]
    assert "FROM grafana_records" in raw and "source = 'autopsy'" in raw
    assert "payload->>'label'" in raw and "title" not in raw


def test_detour_panels_read_the_whitelisted_daily_record_without_place_names() -> None:
    assert "detour" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels()}
    for title in ("Detour: places priced per day", "Detour: median extra minutes"):
        target = panels[title]["targets"][0]
        assert target["format"] == "time_series"
        assert "FROM grafana_records" in target["rawSql"]
        assert "source = 'detour'" in target["rawSql"]
        assert "payload->>'place'" not in target["rawSql"]
        assert "$__timeFilter(observed_at)" in target["rawSql"]


def test_folketing_panels_read_the_whitelisted_bill_records_and_the_poll_status() -> None:
    assert "folketing" in _whitelisted_sources()
    panels = {p["title"]: p for p in _hub_panels()}
    changes = panels["Folketing: stage changes per week"]["targets"][0]
    assert changes["format"] == "time_series"
    assert "FROM grafana_records" in changes["rawSql"]
    assert (
        "source = 'folketing'" in changes["rawSql"] and "kind = 'stage_change'" in changes["rawSql"]
    )
    assert "$__timeFilter(observed_at)" in changes["rawSql"]
    assert "payload->>'title'" not in changes["rawSql"]
    watched = panels["Folketing: watched bills and last poll"]["targets"][0]["rawSql"]
    assert "kind = 'bill'" in watched and "grafana_records" in watched
    assert "source_status" in watched and "last_success" in watched and "last_error" in watched


def test_context_read_view_and_panel_show_resource_and_time_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_context_read") :].split(";")[0]
    assert "FROM mcp_call" in view and "SELECT *" not in view
    assert "hub://%" in view
    columns = view.split("SELECT", 1)[1].split("FROM")[0]
    for hidden in ("token_name", "args_hash", "bytes", "duration_ms", "sources"):
        assert re.search(rf"\b{hidden}\b", columns) is None
    assert "GRANT SELECT ON grafana_context_read TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Starting context: reads per resource per day"][
        "targets"
    ][0]
    assert "FROM grafana_context_read" in target["rawSql"]
    assert "$__timeFilter(at)" in target["rawSql"]


def test_fresh_start_view_and_panels_expose_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_fresh_start_offer") :].split("DO $$")[0]
    view = "\n".join(line for line in view.splitlines() if not line.lstrip().startswith("--"))
    assert "FROM fresh_start_offer o" in view and "SELECT *" not in view
    columns = view.split("CASE")[0]  # the plain columns; item_id only appears in the alive check
    for banned in ("item_name", "item_id", "landmark_label", "landmark_date"):
        assert banned not in columns
    assert "item_name" not in view and "landmark_label" not in view
    assert "GRANT SELECT ON grafana_fresh_start_offer TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels() if p["title"].startswith("Fresh start:")}
    assert len(panels) == 2
    for panel in panels.values():
        target = panel["targets"][0]
        assert target["format"] == "time_series"
        assert "FROM grafana_fresh_start_offer" in target["rawSql"]
        assert "$__timeFilter(" in target["rawSql"]
    assert (
        "alive_after_4w"
        in panels["Fresh start: restarts still alive after 4 weeks"]["targets"][0]["rawSql"]
    )


def test_moot_view_and_panels_show_signal_status_and_times_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_moot") :].split(";")[0]
    assert "FROM moot_suggestion" in view and "SELECT *" not in view
    columns = view.split("SELECT", 1)[1].split("FROM")[0]
    for hidden in ("task_id", "title", "why"):
        assert re.search(rf"\b{hidden}\b", columns) is None
    assert "GRANT SELECT ON grafana_moot TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Moot: suggestions per week by signal"]["targets"][0]
    assert "FROM grafana_moot" in weekly["rawSql"]
    assert "$__timeFilter(created_at)" in weekly["rawSql"]
    answers = panels["Moot: answers by signal"]["targets"][0]
    assert answers["format"] == "table"
    for word in ("accepted", "kept", "GROUP BY signal"):
        assert word in answers["rawSql"]


def test_person_card_view_and_panel_count_views_without_devices() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_ui_card_day") :].split(";")[0]
    assert "FROM ui_event_daily" in view and "SELECT *" not in view
    assert "device_id" not in view  # hashed device ids stay out of Grafana
    assert "GRANT SELECT ON grafana_ui_card_day TO grafana_ro" in sql
    target = {p["title"]: p for p in _hub_panels()}["Person card: views per day"]["targets"][0]
    assert target["format"] == "time_series"
    assert "FROM grafana_ui_card_day" in target["rawSql"]
    assert "card_id = 'person'" in target["rawSql"] and "kind = 'view'" in target["rawSql"]
    assert "$__timeFilter(day)" in target["rawSql"]


def test_stockpile_view_and_panels_show_counts_and_sizes_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_stockpile") :].split(";")[0]
    assert "FROM stockpile_add" in view and "SELECT *" not in view
    for private in ("title", "tmdb_id", "radarr_id"):
        assert private not in view
    assert "GRANT SELECT ON grafana_stockpile TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title in ("Stockpile: films added and undone per week", "Stockpile: GB added per week"):
        target = panels[title]["targets"][0]
        assert "FROM grafana_stockpile" in target["rawSql"]
        assert "$__timeFilter(observed_at)" in target["rawSql"]


def test_standing_order_view_and_panels_leave_out_text_key_and_link() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_standing_order") :].split(";")[0]
    assert "FROM standing_order_verdict" in view and "SELECT *" not in view
    for private in ("text", "key", "link", "next_fire_at"):
        assert not re.search(rf"\b{private}\b", view.split("FROM")[0].split("SELECT")[1])
    assert "GRANT SELECT ON grafana_standing_order TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    weekly = panels["Standing orders: verdict changes per week"]["targets"][0]
    assert weekly["format"] == "time_series"
    assert "FROM grafana_standing_order" in weekly["rawSql"]
    assert "$__timeFilter(observed_at)" in weekly["rawSql"]
    for title in ("Standing orders: promises by verdict", "Standing orders: not armed now"):
        assert "FROM grafana_standing_order" in panels[title]["targets"][0]["rawSql"]
    assert "verdict <> 'armed'" in panels["Standing orders: not armed now"]["targets"][0]["rawSql"]


def test_homework_view_and_panels_show_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_homework_answer") :].split(";")[0]
    assert "FROM homework_answer" in view and "SELECT *" not in view
    for private in ("task_id", "comment_id"):
        assert private not in view
    assert "GRANT SELECT ON grafana_homework_answer TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    answers = panels["Homework desk: answers per week"]["targets"][0]["rawSql"]
    assert "FROM grafana_homework_answer" in answers and "$__timeFilter(observed_at)" in answers
    queue = panels["Homework desk: tasks labelled lektie"]["targets"][0]["rawSql"]
    assert "FROM grafana_records" in queue and "kind = 'task_snapshot'" in queue
    assert "lektie" in queue and "content" not in queue


def test_obsidian_view_and_panels_expose_counts_only() -> None:
    sql = VIEW_SQL.read_text()
    assert "obsidian" in _whitelisted_sources()
    view = sql[sql.index("VIEW grafana_note_folder") :].split(";")[0]
    assert "FROM note" in view and "GROUP BY" in view and "SELECT *" not in view
    columns = view.split("SELECT", 1)[1].split("FROM")[0]
    assert re.findall(r"\bAS (\w+)", columns) == ["folder", "notes", "indexed_at"]
    for hidden in ("title", "tags", "links", "sha", "mtime"):
        assert re.search(rf"\b{hidden}\b", view) is None
    assert (
        re.sub(r"split_part\(path, '/', 1\)|position\('/' IN path\)", "", view).count("path") == 0
    )
    assert "GRANT SELECT ON grafana_note_folder TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    scan = panels["Obsidian: notes indexed and last scan"]["targets"][0]["rawSql"]
    assert "source = 'obsidian'" in scan and "kind = 'vault_scan'" in scan
    assert (
        "FROM grafana_note_folder"
        in panels["Obsidian: notes per top folder"]["targets"][0]["rawSql"]
    )


def test_trip_views_hide_names_destinations_references_and_notes() -> None:
    sql = VIEW_SQL.read_text()
    for name, table in (("grafana_trip", "trip"), ("grafana_trip_booking", "trip_booking")):
        view = sql[sql.index(f"VIEW {name} AS") :].split(";")[0]
        assert f"FROM {table}" in view and "SELECT *" not in view
        for hidden in (
            "name",
            "destination",
            "lat",
            "lon",
            "geo_state",
            "note",
            "reference",
            "title",
        ):
            assert not re.search(rf"\b{hidden}\b", view.replace(f"VIEW {name}", "")), hidden
    assert "GRANT SELECT ON grafana_trip, grafana_trip_booking TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    for title, view in (
        ("Trips: by status", "grafana_trip"),
        ("Trips: packing progress", "grafana_trip"),
        ("Trips: bookings by kind", "grafana_trip_booking"),
    ):
        target = panels[title]["targets"][0]
        assert f"FROM {view}" in target["rawSql"]
        assert target["format"] == "table"


def test_parcel_view_and_panels_never_expose_numbers_or_labels() -> None:
    sql = VIEW_SQL.read_text()
    view = sql[sql.index("VIEW grafana_parcel") :].split(";")[0]
    assert "FROM parcel" in view and "SELECT *" not in view
    for private in ("tracking_number", "label", "status_text", "carrier"):
        assert private not in view
    assert "GRANT SELECT ON grafana_parcel TO grafana_ro" in sql
    panels = {p["title"]: p for p in _hub_panels()}
    by_status = panels["Parcels: by status"]["targets"][0]["rawSql"]
    assert "FROM grafana_parcel" in by_status and "status" in by_status
    days = panels["Parcels: days from registered to delivered"]["targets"][0]
    assert days["format"] == "time_series"
    assert (
        "FROM grafana_parcel" in days["rawSql"] and "$__timeFilter(observed_at)" in days["rawSql"]
    )
    for title in ("Parcels: by status", "Parcels: days from registered to delivered"):
        for private in ("tracking_number", "label"):
            assert private not in panels[title]["targets"][0]["rawSql"]
