"""Registry of optional features and whether this install has them switched on.

Each `Entry` names a source (or feature) that `main.py` only registers when some settings are
present. `evaluate` is pure: it says, for the given settings, whether each entry is registered or
dark and which setting names are missing (names only, never values). The start-up snapshot
(`record_snapshot`) stores one record per entry and day so "dark for N days" and "was on, now
off" can be shown.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.sources.garmin.auth import garmin_enabled
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

SOURCE = "dark_launches"
KIND = "snapshot"


@dataclass(frozen=True)
class Entry:
    name: str
    required: tuple[str, ...]
    owner_step: str
    issue: int | None = None
    since: date | None = None
    # Another way of being on that the plain setting check cannot express (token file, fallback
    # setting). When true the entry is registered whatever `required` says.
    also: Callable[[Settings], bool] | None = None
    # False for entries main.py registers unconditionally (they idle without settings): the
    # registry-agreement test skips them.
    gates_registration: bool = True


def _arr_any(s: Settings) -> bool:
    return (s.sonarr_url is not None and s.sonarr_api_key is not None) or (
        s.radarr_url is not None and s.radarr_api_key is not None
    )


ENTRIES: tuple[Entry, ...] = (
    Entry(
        "inflation",
        ("inflation_category_map",),
        "Set HOMESERVER_INFLATION_CATEGORY_MAP to map budget categories to price groups.",
    ),
    Entry(
        "nature",
        ("nature_enabled",),
        "Set HOMESERVER_NATURE_ENABLED=true.",
    ),
    Entry(
        "todoist",
        ("todoist_token",),
        "Create a Todoist API token and set HOMESERVER_TODOIST_TOKEN.",
    ),
    Entry(
        "commute",
        ("tomtom_api_key", "commute_home", "commute_work"),
        "Get a TomTom API key and set it with HOMESERVER_COMMUTE_HOME and HOMESERVER_COMMUTE_WORK.",
    ),
    Entry(
        "letterboxd", ("letterboxd_user",), "Set HOMESERVER_LETTERBOXD_USER to the profile name."
    ),
    Entry(
        "parcels",
        ("parcels_api_key",),
        "Create a 17TRACK API key and set HOMESERVER_PARCELS_API_KEY.",
        issue=1885,
        gates_registration=False,  # also needs the database, which the registry test lacks
    ),
    Entry(
        "jellyfin",
        ("jellyfin_url", "jellyfin_api_key"),
        "Create a Jellyfin API key and set HOMESERVER_JELLYFIN_URL and _API_KEY.",
    ),
    Entry(
        "arr",
        ("sonarr_url", "sonarr_api_key"),
        "Set the Sonarr or Radarr URL and API key (either service turns it on).",
        also=_arr_any,
        gates_registration=False,
    ),
    Entry(
        "simkl",
        ("simkl_client_id", "simkl_refresh_token"),
        "Create a Simkl app and set HOMESERVER_SIMKL_CLIENT_ID and _REFRESH_TOKEN.",
    ),
    Entry("streaming", ("tmdb_api_key",), "Create a TMDB API key and set HOMESERVER_TMDB_API_KEY."),
    Entry("edition", ("edition_enabled",), "Set HOMESERVER_EDITION_ENABLED=true."),
    Entry("news", ("news_feeds",), "Set HOMESERVER_NEWS_FEEDS to a list of feeds."),
    Entry("github", ("github_token",), "Create a GitHub token and set HOMESERVER_GITHUB_TOKEN."),
    Entry(
        "garmin",
        ("garmin_email", "garmin_password"),
        "Set HOMESERVER_GARMIN_EMAIL and HOMESERVER_GARMIN_PASSWORD, or place the token file.",
        also=garmin_enabled,
    ),
    Entry(
        "agent_runs", ("agent_log_dir",), "Set HOMESERVER_AGENT_LOG_DIR to the agent log folder."
    ),
    Entry(
        "claude_usage",
        ("claude_usage_dir",),
        "Set HOMESERVER_CLAUDE_USAGE_DIR to the synced transcript folder.",
    ),
    Entry(
        "instapaper",
        ("instapaper_access_token",),
        "Run the Instapaper token flow and set HOMESERVER_INSTAPAPER_ACCESS_TOKEN.",
    ),
    Entry(
        "ynab",
        ("ynab_access_token", "ynab_budget_id"),
        "Create a YNAB token and set it with HOMESERVER_YNAB_BUDGET_ID.",
    ),
    Entry("whats_on", ("whats_on_enabled",), "Set HOMESERVER_WHATS_ON_ENABLED=true."),
    Entry(
        "network",
        ("router_url", "router_user", "router_password"),
        "Set the router URL, user and password in HOMESERVER_ROUTER_*.",
    ),
    Entry(
        "line",
        ("line_enabled", "line_router_host"),
        "Set HOMESERVER_LINE_ENABLED=true and HOMESERVER_LINE_ROUTER_HOST (or the router URL).",
        also=lambda s: s.line_enabled and bool(s.router_url),
    ),
    Entry(
        "library",
        ("library_card", "library_pin"),
        "Set HOMESERVER_LIBRARY_CARD and HOMESERVER_LIBRARY_PIN.",
    ),
    Entry(
        "meter",
        ("eloverblik_refresh_token", "eloverblik_metering_point"),
        "Create an Eloverblik refresh token and set it with the metering point id.",
        gates_registration=False,
    ),
    Entry(
        "storygraph",
        ("storygraph_cookie", "storygraph_username"),
        "Set HOMESERVER_STORYGRAPH_COOKIE and HOMESERVER_STORYGRAPH_USERNAME.",
    ),
    Entry(
        "gcal",
        ("google_client_id", "google_client_secret"),
        "Create a Google OAuth client and set its id and secret.",
    ),
)


@dataclass(frozen=True)
class Status:
    name: str
    registered: bool
    missing: tuple[str, ...]
    parked: bool
    owner_step: str
    issue: int | None = None
    since: date | None = None

    @property
    def is_dark(self) -> bool:
        """Dark and not parked: the ones that still need attention."""
        return not self.registered and not self.parked


def _is_set(settings: Settings, name: str) -> bool:
    value = getattr(settings, name)
    return value is not None and value is not False and value != ""


def evaluate(
    settings: Settings, parked: Iterable[str] = (), entries: Sequence[Entry] = ENTRIES
) -> list[Status]:
    parked_names = set(parked)
    result: list[Status] = []
    for entry in entries:
        missing = tuple(n for n in entry.required if not _is_set(settings, n))
        registered = not missing or (entry.also is not None and entry.also(settings))
        result.append(
            Status(
                entry.name,
                registered,
                () if registered else missing,
                entry.name in parked_names,
                entry.owner_step,
                entry.issue,
                entry.since,
            )
        )
    return result


def _streak_start(history: list[tuple[date, bool]], today: date, registered: bool) -> date | None:
    """First day of the current dark streak, or None when registered today."""
    if registered:
        return None
    start = today
    for day, was_registered in sorted(history, reverse=True):
        if was_registered:
            break
        start = day
    return start


def record_snapshot(
    settings: Settings, open_repo: OpenRepo, now: datetime, parked: Iterable[str] | None = None
) -> list[Record]:
    """Store one record per entry for today (local date); safe to re-run the same day."""
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    names = settings.dark_launch_parked_list if parked is None else list(parked)
    statuses = evaluate(settings, names)
    records: list[Record] = []
    with open_repo() as repo:
        previous: dict[str, list[tuple[date, bool]]] = {}
        for rec in repo.list_records(SOURCE, KIND):
            name, _, day = rec.external_id.partition("|")
            if day and day != today.isoformat():
                previous.setdefault(name, []).append(
                    (date.fromisoformat(day), bool(rec.payload.get("registered")))
                )
        for st in statuses:
            history = previous.get(st.name, [])
            first_dark = _streak_start(history, today, st.registered)
            payload = {
                "name": st.name,
                "registered": st.registered,
                "missing": list(st.missing),
                "parked": st.parked,
                "owner_step": st.owner_step,
                "issue": st.issue,
                "first_dark": first_dark.isoformat() if first_dark else None,
                "dark_days": (today - first_dark).days if first_dark else 0,
                "regressed": (not st.registered) and any(reg for _, reg in history),
            }
            rec = Record(SOURCE, KIND, f"{st.name}|{today.isoformat()}", payload, now)
            repo.upsert_record(rec)
            records.append(rec)
        repo.session.commit()
    return records


@dataclass(frozen=True)
class DarkItem:
    name: str
    missing: tuple[str, ...]
    dark_days: int
    regressed: bool
    owner_step: str
    issue: int | None


@dataclass(frozen=True)
class DarkReport:
    items: tuple[DarkItem, ...]
    parked: int
    total: str


NO_SNAPSHOT = "No snapshot yet: the hub records one at start-up."
NOTHING_DARK = "Nothing built is waiting to be switched on."


def total_line(items: Sequence[DarkItem]) -> str:
    if not items:
        return NOTHING_DARK
    longest = max(i.dark_days for i in items)
    unit = "day" if longest == 1 else "days"
    return f"{len(items)} built but not running; longest dark {longest} {unit}"


def latest_report(repo: Repository) -> DarkReport:
    """Dark entries of the newest snapshot, longest dark first; parked ones only count."""
    latest: dict[str, tuple[str, dict[str, Any]]] = {}
    for rec in repo.list_records(SOURCE, KIND):
        name, _, day = rec.external_id.partition("|")
        if day and (name not in latest or day > latest[name][0]):
            latest[name] = (day, rec.payload)
    if not latest:
        return DarkReport((), 0, NO_SNAPSHOT)
    newest = max(day for day, _ in latest.values())
    items: list[DarkItem] = []
    parked = 0
    for name, (day, p) in latest.items():
        if day != newest or p.get("registered"):
            continue
        if p.get("parked"):
            parked += 1
            continue
        items.append(
            DarkItem(
                name,
                tuple(p.get("missing", [])),
                int(p.get("dark_days", 0)),
                bool(p.get("regressed")),
                str(p.get("owner_step", "")),
                p.get("issue"),
            )
        )
    items.sort(key=lambda i: (-i.dark_days, i.name))
    return DarkReport(tuple(items), parked, total_line(items))


def _dark_names_on(repo: Repository, day: date) -> set[str] | None:
    """Names dark and not parked in the latest snapshot on or before `day`; None without any."""
    latest: dict[str, tuple[str, dict[str, Any]]] = {}
    for rec in repo.list_records(SOURCE, KIND):
        name, _, snap_day = rec.external_id.partition("|")
        if (
            snap_day
            and snap_day <= day.isoformat()
            and (name not in latest or snap_day > latest[name][0])
        ):
            latest[name] = (snap_day, rec.payload)
    if not latest:
        return None
    return {n for n, (_, p) in latest.items() if not p.get("registered") and not p.get("parked")}


def review_line(repo: Repository, week_start: date, today: date) -> str | None:
    """One weekly-review line when the set of dark entries changed since the week before."""
    before = _dark_names_on(repo, week_start - timedelta(days=1))
    after = _dark_names_on(repo, min(week_start + timedelta(days=6), today))
    if before is None or after is None or before == after:
        return None
    parts: list[str] = []
    if after - before:
        parts.append("newly dark " + ", ".join(sorted(after - before)))
    if before - after:
        parts.append("no longer dark " + ", ".join(sorted(before - after)))
    return "Built, not running: " + "; ".join(parts)
