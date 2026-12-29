import ipaddress
import re
from datetime import date
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_core import PydanticUndefined
from pydantic_settings import BaseSettings, SettingsConfigDict

from homeserver.sources.commute.windows import DEFAULT_WINDOWS_SPEC, parse_windows
from homeserver.sources.todoist.duration import parse_label_durations


def parse_networks(value: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Parse a comma separated CIDR list; a bare address is a single-host network."""
    return [ipaddress.ip_network(p.strip()) for p in value.split(",") if p.strip()]


def personal(default: Any = PydanticUndefined, **kwargs: Any) -> Any:
    """`Field` that marks a setting as a personal assumption (must be listed in `facts.py`)."""
    return Field(default, json_schema_extra={"personal": True}, **kwargs)


DEFAULT_TRIAGE_TIME = "16:30"


class ModelPrice(BaseModel):
    """USD per million tokens, for each token kind."""

    input: float = Field(ge=0)
    output: float = Field(ge=0)
    cache_read: float = Field(ge=0)
    cache_write: float = Field(ge=0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HOMESERVER_", hide_input_in_errors=True)

    database_url: str
    home_lat: float = personal(ge=-90, le=90)
    home_lon: float = personal(ge=-180, le=180)
    weather_interval_minutes: int = Field(default=15, gt=0)
    weather_max_age_minutes: int = Field(default=45, gt=0)
    # Daily per-model forecast snapshots (one request per model per run).
    weather_forecast_interval_minutes: int = Field(default=1440, gt=0)
    weather_forecast_max_age_minutes: int = Field(default=1560, gt=0)
    # Climate normals (Open-Meteo archive): base years, one request fills the table.
    climate_base_years: str = "1991-2020"
    climate_interval_minutes: int = Field(default=1440, gt=0)
    climate_max_age_minutes: int = Field(default=576000, gt=0)  # the refresh is yearly
    # Danish day-ahead spot prices (Energi Data Service, no key). Area DK1 = west, DK2 = east.
    electricity_area: str = personal("DK1")
    electricity_interval_minutes: int = Field(default=60, gt=0)
    electricity_max_age_minutes: int = Field(default=180, gt=0)
    # The nightly gap healer re-fetches days with no data from the last N local days.
    gap_backfill_days: int = Field(default=7, ge=0, le=60)
    # Wish log (MCP tool calls and searches, no arguments): rows older than this are purged daily.
    wish_log_retention_days: int = Field(default=90, gt=0)
    # Cooling-off drawer: days an item waits before the hub asks, and the YNAB category that
    # "fun money" maps to (used by the decision card).
    cooling_off_days: int = Field(default=14, gt=0, le=365)
    cooling_off_category: str = "Fun money"
    # Todoist is only enabled when a token is set (see docs/ for how to create one).
    todoist_token: SecretStr | None = None
    # Todoist project the meal planner's grocery items go to (blank: the inbox).
    grocery_project_id: str = ""
    todoist_interval_minutes: int = Field(default=15, gt=0)
    todoist_max_age_minutes: int = Field(default=45, gt=0)
    # Tasks with this Todoist label stay out of /today and the screens ("gemt"). Blank: none.
    todoist_hidden_label: str = personal("gemt")
    # Label the "wait" answer of the third-time stop adds (the task is hidden like "gemt" too).
    todoist_waiting_label: str = "venter"
    # Homework desk: label that hands a research errand to the agent, and extra words (comma
    # separated, case-insensitive, e.g. family names) that keep a task out of the queue.
    homework_label: str = "lektie"
    homework_skip_words: str = ""
    # Default task length in minutes per Todoist label, "quick=15,admin=30" (blank: none). Used when
    # a task has no duration of its own; the first matching label wins.
    pencil_label_durations: str = ""
    # Calendar events whose title contains one of these words (comma separated, case-insensitive)
    # switch guest mode on from 1 h before they start. Blank: no calendar trigger.
    guest_keywords: str = personal("gæster,fødselsdag,middag hos os")
    # Google Calendar OAuth (see docs/ for how to create the client). All three are needed.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str | None = None
    # True while the Google Cloud OAuth app has publishing status "Testing": its refresh tokens
    # then expire after 7 days (the runway counts that down from the last consent).
    google_oauth_testing: bool = False
    gcal_interval_minutes: int = Field(default=15, gt=0)
    gcal_max_age_minutes: int = Field(default=45, gt=0)
    # How far back the daily `series_instance` fetch looks (cancelled/moved recurring instances).
    gcal_series_window_days: int = Field(default=56, gt=0)
    # Library loans/reservations (card number or CPR plus PIN). Both are needed; blank means unset.
    library_card: SecretStr | None = None
    library_pin: SecretStr | None = None
    library_interval_minutes: int = Field(default=360, gt=0)
    library_max_age_minutes: int = Field(default=1440, gt=0)
    # StoryGraph list pages read with the long-lived `remember_user_token` cookie (no export, no
    # login). Both the cookie and the username are needed; blank means unset. Refreshed at least
    # every 12 hours (interval never above 720); two missed runs make it stale.
    storygraph_cookie: SecretStr | None = None
    storygraph_username: str | None = personal(None)
    storygraph_interval_minutes: int = Field(default=360, gt=0, le=720)
    storygraph_max_age_minutes: int = Field(default=1440, gt=0)
    # Runway: the cookie's age is counted from the day it was copied out of the browser
    # (YYYY-MM-DD; unset: the runway cannot tell) and it is assumed to last this many days.
    storygraph_cookie_set_on: date | None = None
    storygraph_cookie_lifetime_days: int = Field(default=30, gt=0)
    # Petrol (Blyfri 95) from OK's open feed. The station is an OK station in Aalborg
    # (Ny Kærvej); OK charges one price nationwide, so any station gives the same number.
    fuel_station_id: int = personal(394)
    fuel_interval_minutes: int = Field(default=360, gt=0)
    fuel_max_age_minutes: int = Field(default=1440, gt=0)
    # Commute drive times from TomTom (key needed; the source also needs both coordinates, given
    # as "lat,lon"). Inside the weekday rush windows (default 06:30-08:30 home to work and
    # 15:00-17:30 work to home, local time) it calls TomTom every commute_interval_minutes (5);
    # at all other times every commute_idle_interval_minutes (10), direction by time of day.
    tomtom_api_key: SecretStr | None = None
    commute_home: str | None = personal(None)
    commute_work: str | None = personal(None)
    commute_interval_minutes: int = Field(default=5, gt=0)
    commute_idle_interval_minutes: int = Field(default=10, gt=0)
    commute_windows: str = personal(DEFAULT_WINDOWS_SPEC)
    commute_max_age_minutes: int = Field(default=1440, gt=0)
    # Detour price (#1553): show an errand only if the drive home grows by at most this many min.
    detour_threshold_minutes: int = Field(default=6, gt=0)
    detour_interval_minutes: int = Field(default=30, gt=0)
    detour_max_age_minutes: int = Field(default=1440, gt=0)
    # Eloverblik (Energinet's customer API) smart-meter readings. The refresh token comes from
    # eloverblik.dk (valid one year); both it and the metering point id are needed, blank: off.
    # `meter_extra_dkk_per_kwh` is added per kWh when the tariffs are not known.
    eloverblik_refresh_token: SecretStr | None = None
    eloverblik_metering_point: str | None = None
    meter_extra_dkk_per_kwh: float = personal(default=0.0, ge=0)
    # Runway: the day the refresh token expires (YYYY-MM-DD; unset: the runway cannot tell).
    eloverblik_token_expires: date | None = None
    # Daily poll: the API data arrives with a day's delay, so polling more often is pointless.
    meter_interval_minutes: int = Field(default=1440, ge=1440)
    meter_max_age_minutes: int = Field(default=2880, gt=0)
    # Letterboxd film diary via the user's public RSS feed (a public handle, no login). Blank: off.
    letterboxd_user: str | None = personal(None)
    letterboxd_interval_minutes: int = Field(default=360, gt=0)
    letterboxd_max_age_minutes: int = Field(default=1440, gt=0)
    # Jellyfin shelf (movies and play state). Both the URL and an API key are needed; blank: off.
    jellyfin_url: str | None = None
    jellyfin_api_key: SecretStr | None = None
    jellyfin_interval_minutes: int = Field(default=360, gt=0)
    jellyfin_max_age_minutes: int = Field(default=1440, gt=0)
    media_poster_dir: str = "/data/archive/media-posters"
    # Sonarr/Radarr calendar, queue and health (compose.arr.yaml). A service needs both URL and key;
    # with neither configured the source reports "unconfigured" instead of failing.
    sonarr_url: str | None = None
    sonarr_api_key: SecretStr | None = None
    radarr_url: str | None = None
    radarr_api_key: SecretStr | None = None
    arr_interval_minutes: int = Field(default=30, gt=0)
    arr_max_age_minutes: int = Field(default=120, gt=0)
    # Simkl series lists, ratings and watched episodes (official API). Both blank: off. Get the
    # refresh token once with the device sign-in (wiki page Source-Simkl).
    simkl_client_id: str | None = personal(None)
    simkl_refresh_token: SecretStr | None = None
    # Parcel tracking through the 17TRACK API (docs/parcels.md). Unset: off.
    parcels_api_key: SecretStr | None = None
    # Streaming radar: TMDB watch providers (data from JustWatch) for Letterboxd watchlist films.
    # `streaming_my_services` is a comma list of TMDB provider ids; empty surfaces nothing.
    tmdb_api_key: SecretStr | None = None
    streaming_my_services: str = personal("")
    streaming_free_services: bool = False  # also count DR TV, TV 2 Play and Filmstriben
    streaming_interval_minutes: int = Field(default=1440, ge=1440)  # at most once a day
    streaming_max_age_minutes: int = Field(default=2880, gt=0)
    # Disk guard for the media volume: the host-metrics disk path that holds the downloads, and the
    # percent used from which the Day screen and get_arr_shelf warn.
    arr_media_path: str = "/data"
    arr_disk_warn_percent: float = Field(default=85, gt=0, le=100)
    # Comma separated Radarr/Sonarr tag ids (the id of the `never-trim` tag) whose titles shelf trim
    # never proposes. The arr inventory stores tag ids, not names.
    shelf_trim_protect_tag_ids: str = ""
    # Rainy-day stockpile: lets the hub add films to Radarr (and undo an add). Off by default; the
    # write client methods refuse to run unless enabled. Profile id / root folder default to the
    # first one Radarr reports.
    rainy_stockpile_enabled: bool = False
    rainy_stockpile_quality_profile_id: int | None = None
    rainy_stockpile_root_folder: str | None = None
    # The Edition: morning headlines (title, link, outlet, time; no bodies) from public RSS feeds.
    # Off unless enabled. One request per feed per day; terms in docs/news-sources.md.
    edition_enabled: bool = False
    edition_dr_url: str = "https://www.dr.dk/nyheder/service/feeds/senestenyt"
    edition_nordjyske_url: str = "https://www.nordjyske.dk/rss/nyheder"
    edition_interval_minutes: int = Field(default=1440, ge=1440)  # at most once a day
    edition_max_age_minutes: int = Field(default=2880, gt=0)
    # Breaking news (#344): a JSON list of {"name", "url", "marker": "category:<text>" or
    # "title_prefix:<text>"}. Empty (the default) disables the source. Per docs/news-sources.md the
    # spike found no verified breaking marker in any feed, so none is configured by default.
    news_feeds: str = ""
    news_interval_minutes: int = Field(default=3, gt=0)
    news_max_age_minutes: int = Field(default=20, gt=0)
    # GitHub dev activity counts (read-only token). Only enabled when a token is set.
    github_token: SecretStr | None = None
    github_repo: str = "Hebbe1234/HomeServer"
    # Unblock desk: how many owner (`needs-human`) items to show, best first.
    unblock_limit: int = Field(default=3, ge=1, le=20)
    # The suggested tinker hour never starts or ends inside these local hours (22 means 22:00).
    unblock_quiet_from_hour: int = Field(default=22, ge=0, le=23)
    unblock_quiet_until_hour: int = Field(default=7, ge=0, le=23)
    # Pruning review: a new snapshot (shown as due on the Admin page) this many days after the last.
    pruning_review_interval_days: int = Field(default=90, gt=0)
    github_interval_minutes: int = Field(default=30, gt=0)
    github_max_age_minutes: int = Field(default=120, gt=0)
    # Admin page (backlog ideas). Both must be set to enable it: a separate GitHub token used
    # only server-side, and a shared guard secret sent as the X-Admin-Token header.
    github_admin_token: SecretStr | None = None
    admin_token: SecretStr | None = None
    # Garmin Connect (unofficial). Enabled when the token file exists (made by
    # `python -m homeserver.sources.garmin.login`, mode 600) or when email and password are set.
    garmin_email: str | None = None
    garmin_password: SecretStr | None = None
    garmin_token_file: str = "/garmin/token"  # noqa: S105 - a path, not a secret
    garmin_interval_minutes: int = Field(default=120, gt=0)
    garmin_max_age_minutes: int = Field(default=720, gt=0)
    # Runway: how long a Garmin login (the token file's age) is assumed to stay valid.
    garmin_session_lifetime_days: int = Field(default=365, gt=0)
    # Claude Code transcripts (*.jsonl) read for token usage. Unset: the source is off.
    claude_usage_dir: str | None = None
    # Retyped (#1080): off unless true. Reads only the owner's own typed prompts from the
    # claude-usage transcript copy, locally, to spot instructions that keep coming back.
    retyped_enabled: bool = False
    # Obsidian vault (read-only mount, #30): the notes source is registered when set and stays idle
    # while the directory is missing. FOLDERS (comma separated, relative to the vault) is the
    # allow-list; empty means the whole vault. EXCLUDE names extra folders or files to skip.
    obsidian_dir: str | None = None
    obsidian_folders: str = ""
    obsidian_exclude: str = ""
    obsidian_interval_minutes: int = Field(default=30, gt=0)
    obsidian_max_age_minutes: int = Field(default=180, gt=0)
    # Mail capture: poll a dedicated IMAP mailbox and turn mail from the allow-listed senders
    # (comma separated) into captures. Off unless enabled and fully configured.
    mail_capture_enabled: bool = False
    mail_imap_host: str | None = None
    mail_imap_port: int = Field(default=993, gt=0)
    mail_imap_user: str | None = None
    mail_imap_password: str | None = None
    mail_allowed_senders: str = ""
    # Directory of the scheduled agents' run logs (read-only mount); the agent_runs source is
    # registered when set and stays idle while the directory is missing.
    agent_log_dir: str | None = None
    agent_runs_interval_minutes: int = Field(default=60, gt=0)
    agent_runs_max_age_minutes: int = Field(default=240, gt=0)
    # Optional token budget for the agent traffic light (#1639); unset = the check is off.
    agent_gate_5h_tokens: int | None = Field(default=None, gt=0)
    agent_gate_7d_tokens: int | None = Field(default=None, gt=0)
    claude_usage_interval_minutes: int = Field(default=10, gt=0)
    claude_usage_max_age_minutes: int = Field(default=120, gt=0)
    # Price overrides for the usage cost ESTIMATE, as JSON in HOMESERVER_CLAUDE_USAGE_PRICES:
    # {"opus": {"input": 5, "output": 25, "cache_read": 0.5, "cache_write": 6.25}} (USD per
    # million tokens). A key matches every model name containing it; the longest match wins.
    # Entries are merged over the built-in defaults in `homeserver.queries`.
    claude_usage_prices: dict[str, ModelPrice] = Field(default_factory=dict)
    # Authentication (docs/superpowers/specs/2026-11-26-remote-access-design.md). Default deny:
    # every request needs a valid bearer token or must come straight from a trusted network.
    # Set false only for the audit rollout step (denials are logged, nothing is blocked).
    auth_enforce: bool = True
    # Comma separated CIDRs (e.g. "10.0.0.0/24") whose DIRECT requests count as the owner's LAN
    # (read + additive writes, no login), for the kitchen tablets. Empty = nobody is trusted.
    # Loopback, 0.0.0.0/0 and ranges overlapping loopback are rejected. Requests carrying proxy
    # headers (X-Forwarded-For, Tailscale-*, ...) are never trusted, whatever their address.
    trusted_networks: str = personal("")
    # Browser sign-in with Google (OIDC authorization code + PKCE, reuses the Google client id and
    # secret of the Calendar source). The redirect URI must be registered with the Google client,
    # e.g. https://<tailnet-name>/auth/callback. Allowed: the email list (verified emails) and/or
    # the immutable `sub`; with neither set sign-in stays off. Prefer pinning `sub` once known.
    auth_redirect_uri: str | None = None
    owner_emails: str = personal("")
    owner_sub: str | None = personal(None)
    # Addresses inside the trusted networks that are NEVER trusted by address (the server's own
    # LAN IP, so a local proxy or process cannot borrow the LAN's trust). They need a token.
    untrusted_addresses: str = ""
    # Comma separated host names or IPs of the reverse proxy in front of the app on the LAN (the
    # `caddy` service of compose.https.yaml). A request from exactly one of these carrying a single
    # X-Forwarded-For address (which Caddy sets itself, overwriting any client value) is judged by
    # that address, so Cast displays behind the HTTPS overlay keep the LAN's trust. Any other proxy
    # hint (Tailscale-*, Via, Forwarded, ...) or a client outside the trusted networks still needs
    # a token. Empty = forwarded requests are never trusted.
    trusted_proxy_hosts: str = ""
    # Instapaper bookmarks (API v2, personal access token). Only enabled when a token is set.
    instapaper_access_token: SecretStr | None = None
    instapaper_interval_minutes: int = Field(default=120, gt=0)
    instapaper_max_age_minutes: int = Field(default=720, gt=0)
    # YNAB budget (official API, personal access token). Enabled only when both the token and the
    # budget id are set; the budget is never guessed.
    ynab_access_token: SecretStr | None = None
    ynab_budget_id: str | None = None
    ynab_interval_minutes: int = Field(default=30, gt=0)
    ynab_max_age_minutes: int = Field(default=360, gt=0)
    # Comma list of YNAB category names (case-insensitive) that count as discretionary spending
    # for the event price tags.
    ynab_discretionary_categories: str = personal(
        "Eating out,Fun,Entertainment,Restaurants,Hobbies"
    )
    # Lumpy months (#1618): the smallest outflow (main currency unit) that counts as a lump.
    lumps_min_amount: float = Field(default=500, gt=0)
    # "Worth it?" cards (#1086): a past purchase at or above the amount (kroner), in one of the
    # comma-listed YNAB categories (case-insensitive) and at least this many days old.
    worthit_min_amount: int = personal(default=300, gt=0)
    worthit_categories: str = personal("Shopping,Electronics,Hobbies")
    worthit_delay_days: int = Field(default=21, ge=0)
    # Local network devices via the router's web UI (i4882). Enabled only when URL, user and
    # password are all set; use a read-only router user if the router has one.
    router_url: str | None = None
    router_user: str | None = None
    router_password: SecretStr | None = None
    router_interval_minutes: int = Field(default=5, gt=0)
    router_max_age_minutes: int = Field(default=30, gt=0)
    # Line quality: every minute a TCP connect to the router, a DNS lookup and an HTTPS HEAD, one
    # `probe` record per target. Off unless line_enabled. The router host falls back to the host
    # of router_url when unset.
    line_enabled: bool = False
    line_router_host: str | None = None
    line_router_port: int = Field(default=80, gt=0, le=65535)
    line_dns_name: str = "example.com"
    line_https_url: str = "https://example.com/"
    line_interval_minutes: int = Field(default=1, gt=0)
    line_max_age_minutes: int = Field(default=10, gt=0)
    # Optional nightly download test at 03:30 local: one GET of a fixed 5-10 MB file, stored as a
    # `download` record (seconds, Mbit/s). Empty: off. line_paid_mbit is the speed you pay for;
    # when set, the verdict says so if the nights' median stays under 70% of it.
    line_download_url: str | None = None
    line_paid_mbit: float | None = Field(default=None, gt=0)
    # What's on in Aalborg (public event feeds, no credentials). Set false to switch it off.
    whats_on_enabled: bool = True
    whats_on_interval_minutes: int = Field(default=360, gt=0)
    whats_on_max_age_minutes: int = Field(default=1440, gt=0)
    # Aalborg Bibliotekerne events: children's events are dropped by default; branches is a comma
    # list of branch names (e.g. "Hovedbiblioteket,Nørresundby Bibliotek"), empty means all.
    library_exclude_children: bool = True
    library_branches: str = personal("")
    # Host metrics (disk, memory, load, database size). Disk paths are comma separated.
    server_health_interval_minutes: int = Field(default=5, gt=0)
    # Squeeze gauge: hourly memory/IO pressure (PSI), swap and agent processes. On by default.
    squeeze_enabled: bool = True
    squeeze_interval_minutes: int = Field(default=60, gt=0)
    squeeze_max_age_minutes: int = Field(default=180, gt=0)
    # Dir with squeeze-docker.json, written daily by deploy/squeeze-sample.sh (read-only mount).
    # Unset means the Docker ledger is idle.
    squeeze_dir: str | None = None
    # Build cache cap in GB: the deploy prunes down to it; the squeezer rule flags a cache above it.
    build_cache_cap_gb: int = Field(default=10, ge=0)
    # Squeezer rule: swap at or above squeeze_swap_pct for squeeze_swap_hours; a container above
    # squeeze_container_pct of its mem_limit; agents holding squeeze_agent_share_pct of tracked RAM.
    squeeze_swap_hours: int = Field(default=6, gt=0)
    squeeze_swap_pct: int = Field(default=80, gt=0, le=100)
    squeeze_container_pct: int = Field(default=90, gt=0, le=100)
    squeeze_agent_share_pct: int = Field(default=50, gt=0, le=100)
    server_health_max_age_minutes: int = Field(default=15, gt=0)
    server_health_disk_paths: str = "/,/data"
    # Hourly snapshot of the runway (days left per expirable), kept for the Grafana chart.
    runway_interval_minutes: int = Field(default=60, gt=0)
    runway_max_age_minutes: int = Field(default=180, gt=0)
    # Weekly table sizes and the nightly dump's size/duration (data diet); the dump log is read
    # from backup_dir.
    data_diet_interval_minutes: int = Field(default=10080, gt=0)
    data_diet_max_age_minutes: int = Field(default=20160, gt=0)
    # NOAA Kp index and forecast (space weather), one small JSON file every 3 hours.
    space_weather_interval_minutes: int = Field(default=180, gt=0)
    space_weather_max_age_minutes: int = Field(default=540, gt=0)
    # Personal inflation: Statistics Denmark PRIS01 per mapped commodity group. Map is
    # "YNAB category group=PRIS01 code;..." (empty: source off). Monthly figures, polled daily.
    inflation_category_map: str = ""
    inflation_interval_minutes: int = Field(default=1440, gt=0)
    inflation_max_age_minutes: int = Field(default=4320, gt=0)
    # DMI tide gauges (water level sea_reg, temperature tw): station:param+param, comma separated.
    fjord_stations: str = personal("20302:sea_reg,20423:sea_reg+tw")
    fjord_interval_minutes: int = Field(default=10, gt=0)
    fjord_max_age_minutes: int = Field(default=30, gt=0)
    fjord_value_max_age_minutes: int = Field(default=120, gt=0)
    fjord_surge_limit_cm: float = 100.0  # storm-surge limit until 30 days of history exist
    # Birds logged near home on GBIF, counted per species and week. One poll a day.
    nature_enabled: bool = True
    nature_radius_km: float = Field(default=10.0, gt=0, le=50)
    nature_interval_minutes: int = Field(default=1440, ge=1440)
    nature_max_age_minutes: int = Field(default=2880, gt=0)
    # Danish Parliament open data (oda.ft.dk, no key): bills touching these topics (comma
    # separated, case-insensitive substring match; YNAB category names are added). One poll a day.
    folketing_enabled: bool = True
    folketing_topics: str = "elafgift,energi,registreringsafgift,bil,bibliotek,Aalborg,husleje"
    folketing_interval_minutes: int = Field(default=1440, ge=1440)
    folketing_max_age_minutes: int = Field(default=2880, gt=0)
    # Calendar feed (GET /feed/calendar.ics): which hub-derived events it carries. Library titles
    # are personal, so they stay out of the feed unless feed_include_titles is set.
    feed_include_birthdays: bool = True
    feed_include_goals: bool = True
    feed_include_library: bool = True
    feed_include_titles: bool = False
    # Days before a birthday for the "buy a gift" all-day nudge; 0 switches it off.
    feed_gift_nudge_days: int = Field(default=7, ge=0, le=60)
    # Directory with the nightly dumps (mounted read-only). Unset: skip the freshness check.
    backup_dir: str | None = "/backups"
    # Local copies (<bookmark id>.html and .txt) of saved Instapaper pages.
    archive_dir: str = "/data/archive"
    # Nightly archive job (runs when an Instapaper token is set): UTC hour, fetches per minute,
    # fetches per run, and the disk guard (stop below the free space or at the archive size cap).
    archive_hour_utc: int = Field(default=2, ge=0, le=23)
    search_reindex_hour_utc: int = Field(default=3, ge=0, le=23)
    # Monthly sealed evening (a secret event pick revealed two hours before); off = no pick job.
    sealed_evening_enabled: bool = True
    # Nightly spoken brief (MP3 via Piper in its own virtualenv): local time, folder, files kept.
    spoken_brief_enabled: bool = True
    spoken_brief_hour_local: int = Field(default=6, ge=0, le=23)
    spoken_brief_minute_local: int = Field(default=30, ge=0, le=59)
    spoken_brief_dir: str = "/data/brief"
    spoken_brief_keep: int = Field(default=14, gt=0)
    piper_python: str | None = "/opt/piper/bin/python"
    piper_voice: str = "/opt/piper-voices/en_GB-alan-medium.onnx"
    archive_rate_per_minute: int = Field(default=5, gt=0)
    archive_run_cap: int = Field(default=500, gt=0)
    archive_min_free_mb: int = Field(default=5000, ge=0)
    archive_max_mb: int = Field(default=10000, gt=0)
    # Plain-text life: one markdown file per day under vault_dir (unset: the nightly job is off).
    # Written at the given local time for yesterday; nothing is written below the free-space floor.
    vault_dir: str | None = None
    # Revealed priorities rulebook (YAML, see homeserver.priorities); blank turns the feature off.
    priorities_file: str | None = None
    vault_hour_local: int = Field(default=1, ge=0, le=23)
    vault_minute_local: int = Field(default=0, ge=0, le=59)
    vault_min_free_mb: int = Field(default=1000, ge=0)
    vault_include_mood: bool = True
    # Night scribe spike (issue #777): a local LLM (Ollama, compose.llm.yaml) that writes one-line
    # gists of archived articles. Off by default; see docs/llm-spike.md.
    llm_enabled: bool = False
    llm_base_url: str = "http://ollama:11434"
    llm_model: str = "qwen2.5:3b"
    llm_gist_hour_utc: int = Field(default=4, ge=0, le=23)
    llm_max_per_night: int = Field(default=50, gt=0)
    # Dark launches (issue #1643): comma separated optional feature names the owner has parked on
    # purpose; they are reported with parked=true and not counted as dark.
    dark_launch_parked: str = ""
    # HTTPS name served by Caddy (compose.https.yaml); the runway reads its certificate expiry.
    # runway_cert_address ("host:port", e.g. "caddy:443") is where to connect when the name is not
    # reachable from the app container. Neither set: the certificate item is "unknown".
    public_host: str | None = None
    runway_cert_address: str | None = None
    # Thresholds for the server health verdict (percent of disk used / memory available, hours).
    health_disk_warn_percent: float = Field(default=85, gt=0, le=100)
    health_disk_critical_percent: float = Field(default=95, gt=0, le=100)
    health_backup_warn_hours: float = Field(default=36, gt=0)
    health_backup_critical_hours: float = Field(default=72, gt=0)
    health_memory_warn_percent: float = Field(default=10, gt=0, le=100)
    # Cast display: the custom receiver's app id and an optional "name=ip" list (comma separated)
    # used when discovery misses a device, e.g. "Kitchen=10.0.0.135,Bedroom=10.0.0.165".
    cast_app_id: str | None = None
    cast_devices: str = personal("")
    log_level: str = "INFO"
    # Sky tonight: show when Kp reaches the threshold in a dark stretch with cloud below the
    # limit (percent). sky_show_stars adds a "clear stars" line on clear nights without aurora.
    sky_kp_threshold: float = Field(default=5.0, ge=0, le=9)
    sky_cloud_max_pct: float = Field(default=40.0, gt=0, le=100)
    sky_show_stars: bool = False
    # Evening triage: from this local time (HH:MM) the Day screen opens the triage card by itself
    # while overdue tasks remain. A bad value falls back to 16:30.
    triage_time: str = "16:30"
    # Time zone that decides where a day starts and ends (IANA name, e.g. Europe/Copenhagen).
    timezone: str = personal("Europe/Copenhagen")
    # Owner devices (comma separated MACs) whose Wi-Fi presence tells whether the owner is home.
    # Blank: no presence inference.
    presence_device_macs: str = personal("")
    errand_max_km: float = Field(default=3.0, gt=0)  # longest one-way walk suggested for an errand
    # Away detector: calendar titles containing one of these words (comma separated, case
    # insensitive) mark a trip when the event spans at least away_min_days days; an absence of
    # the owner's devices of at least away_presence_hours counts as away too.
    away_keywords: str = personal("ferie,vacation,holiday,rejse,trip")
    away_min_days: int = Field(default=2, ge=1)
    away_presence_hours: float = Field(default=36, gt=0)
    away_lookback_days: int = Field(default=30, ge=1)
    # Hub-made Todoist tasks (docs/hub-tasks.md): off by default, and in dry run (only logs the
    # planned actions) until the owner turns it off. Each rule is switched on separately. Blank
    # project id: the inbox. Needs todoist_token.
    hub_tasks_enabled: bool = False
    hub_tasks_dry_run: bool = True
    hub_tasks_project_id: str = ""
    hub_tasks_rule_library: bool = False
    hub_tasks_rule_source_failing: bool = False
    hub_tasks_rule_backup: bool = False
    hub_tasks_minutes: int = Field(default=30, ge=1)
    # Horizon (things to look forward to): calendar titles containing one of these words (comma
    # separated, case insensitive) count as nice; the horizon is empty when nothing nice falls
    # within horizon_empty_days days.
    horizon_keywords: str = personal(
        "concert,koncert,teater,theatre,trip,rejse,ferie,middag,dinner,fest,party,besøg"
    )
    horizon_empty_days: int = Field(default=14, ge=1)
    # Welfare watch (off by default): when no sign of life (presence, Todoist, check-ins, GitHub,
    # Claude usage, Garmin, "I'm fine") is seen for welfare_nudge_after_hours the owner is nudged;
    # still silent welfare_alert_after_hours after the nudge, the alert fires (once per episode).
    welfare_enabled: bool = False
    welfare_nudge_after_hours: float = Field(default=36, gt=0)
    welfare_alert_after_hours: float = Field(default=12, gt=0)
    # Dry run (default) only logs what would be sent; otherwise welfare_notify_cmd is run through
    # `bash -c` with the text in $WELFARE_MESSAGE. See docs/welfare.md.
    welfare_dry_run: bool = True
    welfare_notify_cmd: str = ""
    welfare_check_minutes: int = Field(default=15, ge=1)
    # Before-you-go card shows this many days ahead of a trip; re-entry card this many days after.
    reentry_lead_days: int = Field(default=3, ge=1)
    reentry_back_days: int = Field(default=2, ge=1)
    # Light budget note and GET /light only on days with less daylight than this many hours.
    light_max_daylight_hours: float = Field(default=9, gt=0)
    # Pocket check: things to always carry (comma separated), and the Todoist label that marks an
    # errand task (case insensitive).
    pocket_always: str = ""
    pocket_errand_label: str = "errand"
    # Fresh start: a goal with no progress for fresh_start_goal_lapse_days has lapsed; a restart is
    # offered at fresh_start_restart_factor of the previous load (0.5 = half).
    fresh_start_goal_lapse_days: int = Field(default=14, ge=1)
    fresh_start_restart_factor: float = Field(default=0.5, gt=0, le=1)
    # Day screen note budget: when on, the web app shows at most ui_note_budget unsolicited notes
    # (protected and urgent ones always) ranked by action rate and folds the rest behind "More".
    ui_collapse_enabled: bool = False
    ui_note_budget: int = Field(default=3, ge=1)
    # Directory with the built web app (web/dist). Unset: the hub serves only the API.
    web_dist: str | None = None
    # Comma separated Host header names accepted by REST and MCP (DNS-rebinding protection).
    allowed_hosts: str = "localhost,127.0.0.1"

    def shelf_trim_protected_tags(self) -> frozenset[int]:
        return frozenset(
            int(p) for p in self.shelf_trim_protect_tag_ids.split(",") if p.strip().isdigit()
        )

    def cast_device_hosts(self) -> dict[str, str]:
        pairs = (part.split("=", 1) for part in self.cast_devices.split(",") if "=" in part)
        return {name.strip(): host.strip() for name, host in pairs}

    @field_validator("trusted_networks")
    @classmethod
    def _check_trusted_networks(cls, value: str) -> str:
        for net in parse_networks(value):
            if net.prefixlen == 0 or net.overlaps(ipaddress.ip_network("127.0.0.0/8")):
                raise ValueError(f"trusted network {net} is too wide or covers loopback")
            if net.overlaps(ipaddress.ip_network("::1/128")):
                raise ValueError(f"trusted network {net} covers loopback")
        return value

    @property
    def library_branch_list(self) -> list[str]:
        return [b.strip() for b in self.library_branches.split(",") if b.strip()]

    @property
    def owner_email_list(self) -> list[str]:
        return [e.strip().lower() for e in self.owner_emails.split(",") if e.strip()]

    @property
    def untrusted_address_list(self) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        return parse_networks(self.untrusted_addresses)

    @property
    def trusted_proxy_host_list(self) -> list[str]:
        return [h.strip() for h in self.trusted_proxy_hosts.split(",") if h.strip()]

    @property
    def dark_launch_parked_list(self) -> list[str]:
        return [p.strip() for p in self.dark_launch_parked.split(",") if p.strip()]

    @property
    def streaming_my_service_ids(self) -> frozenset[int]:
        return frozenset(
            int(part) for part in self.streaming_my_services.split(",") if part.strip().isdigit()
        )

    @property
    def mail_allowed_sender_list(self) -> list[str]:
        return [a.strip().lower() for a in self.mail_allowed_senders.split(",") if a.strip()]

    @property
    def obsidian_folder_list(self) -> list[str]:
        return [f.strip() for f in self.obsidian_folders.split(",") if f.strip()]

    @property
    def obsidian_exclude_list(self) -> list[str]:
        return [f.strip() for f in self.obsidian_exclude.split(",") if f.strip()]

    @property
    def trusted_network_list(self) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        return parse_networks(self.trusted_networks)

    @field_validator(
        "todoist_token",
        "github_token",
        "github_admin_token",
        "admin_token",
        "garmin_email",
        "garmin_password",
        "claude_usage_dir",
        "obsidian_dir",
        "squeeze_dir",
        "mail_imap_host",
        "mail_imap_user",
        "mail_imap_password",
        "agent_log_dir",
        "instapaper_access_token",
        "ynab_access_token",
        "ynab_budget_id",
        "router_url",
        "cast_app_id",
        "router_user",
        "router_password",
        "tomtom_api_key",
        "commute_home",
        "commute_work",
        "letterboxd_user",
        "simkl_client_id",
        "simkl_refresh_token",
        "parcels_api_key",
        "jellyfin_url",
        "jellyfin_api_key",
        "sonarr_url",
        "sonarr_api_key",
        "radarr_url",
        "radarr_api_key",
        "tmdb_api_key",
        "library_card",
        "library_pin",
        "storygraph_cookie",
        "storygraph_username",
        "google_client_id",
        "google_client_secret",
        "google_redirect_uri",
        "auth_redirect_uri",
        "owner_sub",
        "web_dist",
        "backup_dir",
        "vault_dir",
        "priorities_file",
        "public_host",
        "runway_cert_address",
        "storygraph_cookie_set_on",
        "eloverblik_refresh_token",
        "eloverblik_metering_point",
        "eloverblik_token_expires",
        "rainy_stockpile_quality_profile_id",
        "rainy_stockpile_root_folder",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # compose passes an empty string when the variable is not set in .env
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("commute_windows", mode="before")
    @classmethod
    def _windows_valid(cls, value: object) -> object:
        # compose passes an empty string when unset: use the default windows then
        if value is None or (isinstance(value, str) and not value.strip()):
            return DEFAULT_WINDOWS_SPEC
        if isinstance(value, str):
            try:
                parse_windows(value)
            except ValueError as exc:
                raise ValueError(str(exc)) from None
        return value

    @field_validator("commute_home", "commute_work")
    @classmethod
    def _lat_lon(cls, value: str | None) -> str | None:
        if value is None:
            return None
        # Never echo the value: it is a home or work location.
        parts = [p.strip() for p in value.split(",")]
        try:
            if len(parts) != 2:
                raise ValueError
            lat, lon = float(parts[0]), float(parts[1])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
        except ValueError:
            raise ValueError('must be "lat,lon" with valid coordinates') from None
        return f"{parts[0]},{parts[1]}"

    @field_validator("pencil_label_durations")
    @classmethod
    def _valid_label_durations(cls, value: str) -> str:
        parse_label_durations(value)
        return value

    @property
    def pencil_label_duration_map(self) -> dict[str, int]:
        return parse_label_durations(self.pencil_label_durations)

    @field_validator("presence_device_macs")
    @classmethod
    def _valid_macs(cls, value: str) -> str:
        for mac in (p.strip() for p in value.split(",") if p.strip()):
            if not re.fullmatch(r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", mac):
                raise ValueError("must be a comma separated list of MAC addresses")
        return value

    @property
    def presence_device_mac_list(self) -> list[str]:
        return [p.strip().lower() for p in self.presence_device_macs.split(",") if p.strip()]

    @property
    def horizon_keyword_list(self) -> list[str]:
        return [p.strip() for p in self.horizon_keywords.split(",") if p.strip()]

    @property
    def pocket_always_list(self) -> list[str]:
        return [p.strip() for p in self.pocket_always.split(",") if p.strip()]

    @property
    def away_keyword_list(self) -> list[str]:
        return [p.strip() for p in self.away_keywords.split(",") if p.strip()]

    @field_validator("triage_time", mode="before")
    @classmethod
    def _triage_time_or_default(cls, value: object) -> str:
        match = (
            re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip()) if isinstance(value, str) else None
        )
        if match and int(match[1]) <= 23 and int(match[2]) <= 59:
            return f"{int(match[1]):02d}:{match[2]}"
        return DEFAULT_TRIAGE_TIME

    @field_validator("climate_base_years")
    @classmethod
    def _valid_base_years(cls, value: str) -> str:
        from homeserver.sources.climate.client import parse_base_years

        start, end = parse_base_years(value)
        return f"{start}-{end}"

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown time zone: {value!r}") from None
        return value

    @property
    def server_health_disk_path_list(self) -> list[str]:
        return [p.strip() for p in self.server_health_disk_paths.split(",") if p.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
