import calendar
import itertools
import logging
import os
import statistics
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from threading import Lock
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlsplit
from weakref import WeakKeyDictionary
from zoneinfo import ZoneInfo

from homeserver.agent_gate import WEEK, BudgetVerdict, UsageBucket, budget_verdict
from homeserver.agent_yield import (
    MEDIAN_WINDOW,
    RunWindow,
    SkipTick,
    UsageHour,
    YieldEvent,
    YieldResult,
    compute_yield,
)
from homeserver.away import AwayWindow, detect_away
from homeserver.box_pet import BoxPet, Signals, box_pet
from homeserver.core.clock import Clock
from homeserver.core.config import ModelPrice, Settings
from homeserver.daykind import holiday_days
from homeserver.errata import note_claim
from homeserver.goals import METRICS, Status, pace
from homeserver.history import completions_from_snapshots
from homeserver.inflation import (
    CategoryInput,
    PersonalInflation,
    month_back,
    personal_inflation,
)
from homeserver.loan_forecast import (
    LoanForecast,
    finished_books,
    forecast_loan,
    on_storygraph,
    pages_left,
    reading_pace,
)
from homeserver.lumps import LumpsResult, build_result, detect, transactions_from_payloads
from homeserver.news import (
    ACTIVE_WINDOW,
    DISMISS_TTL,
    BreakingCandidate,
    active_items,
    item_id,
)
from homeserver.normals import get_unusual
from homeserver.presence import away_blocks, owner_changes
from homeserver.runway import disk_items
from homeserver.shelf_trim import ShelfTitle, ShelfTrim, shelf_trim
from homeserver.ship_clock import THROUGHPUT_DAYS, DayPoint, ShipClockProjection, WhatIf
from homeserver.ship_clock import project as project_ship
from homeserver.ship_clock import what_if as what_if_ship
from homeserver.sources.base import Record, Source
from homeserver.sources.commute.windows import parse_windows
from homeserver.sources.inflation.client import ATTRIBUTION as INFLATION_ATTRIBUTION
from homeserver.sources.inflation.client import parse_category_map
from homeserver.sources.streaming.links import WatchLink, watch_links
from homeserver.sources.whats_on.seen import SeenFilms, normalize_title
from homeserver.store.repo import Repository
from homeserver.subscription_pulse import (
    SubscriptionsResult,
    build_view,
    cost_line,
    last_used_dates,
)

if TYPE_CHECKING:  # dossier imports sky, which imports this module
    from homeserver.dossier import Dossier, ForecastHour, RelatedHit
    from homeserver.horizon import Horizon, HorizonPick
    from homeserver.price_tags import PriceTag


@dataclass(frozen=True)
class WeatherResult:
    temperature_c: float
    wind_kmh: float
    weather_code: int
    as_of: datetime  # observation time, timezone-aware UTC
    stale: bool


def get_current_weather(repo: Repository, settings: Settings, clock: Clock) -> WeatherResult | None:
    """Latest stored observation, or None if there is none yet.

    Old data is still returned when fetches fail; it is just marked stale.
    """
    record = repo.latest_record("weather", "current")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)  # whatever the DB session timezone is
    max_age = timedelta(minutes=settings.weather_max_age_minutes)
    return WeatherResult(
        temperature_c=record.payload["temperature_c"],
        wind_kmh=record.payload["wind_kmh"],
        weather_code=record.payload["weather_code"],
        as_of=observed_at,
        stale=clock.now() - observed_at > max_age,
    )


@dataclass(frozen=True)
class TaskResult:
    id: str
    content: str
    due: str | None  # ISO date or datetime
    priority: int  # 1 (normal) .. 4 (urgent)
    project_id: str
    labels: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class TaskListResult:
    tasks: list[TaskResult]  # soonest due first, undated last
    as_of: datetime  # time of the snapshot, timezone-aware UTC
    stale: bool


def get_tasks(repo: Repository, settings: Settings, clock: Clock) -> TaskListResult | None:
    """Active tasks from the latest Todoist snapshot, or None if there is none yet."""
    record = repo.latest_record("todoist", "task_snapshot")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)
    tasks = [
        TaskResult(
            id=t["id"],
            content=t["content"],
            due=t.get("due"),
            priority=t["priority"],
            project_id=t["project_id"],
            labels=list(t.get("labels", [])),
        )
        for t in record.payload["tasks"]
    ]
    # Dated tasks first by due day, then urgent first, then by due time and text for a stable
    # order; undated tasks last.
    tasks.sort(
        key=lambda t: (t.due is None, (t.due or "")[:10], -t.priority, t.due or "", t.content, t.id)
    )
    max_age = timedelta(minutes=settings.todoist_max_age_minutes)
    return TaskListResult(tasks=tasks, as_of=observed_at, stale=clock.now() - observed_at > max_age)


GRAVEYARD_THRESHOLD = 3  # postponements before a task counts as stuck


@dataclass(frozen=True)
class TaskDrift:
    id: str
    content: str
    due: str | None
    project_id: str
    labels: list[str]
    first_seen: datetime  # first snapshot holding the task, timezone-aware UTC
    postponements: int  # times the due day moved later


@dataclass(frozen=True)
class RescheduleRate:
    key: str  # project id or label name
    tasks: int  # active, non-recurring tasks with this key
    postponements: int
    rate: float  # postponements per task


@dataclass(frozen=True)
class TaskDriftResult:
    tasks: list[TaskDrift]  # active non-recurring tasks, most postponed first
    by_project: list[RescheduleRate]  # highest rate first
    by_label: list[RescheduleRate]
    as_of: datetime
    stale: bool


def _rates(groups: dict[str, list[TaskDrift]]) -> list[RescheduleRate]:
    rates = [
        RescheduleRate(
            key=key,
            tasks=len(tasks),
            postponements=sum(t.postponements for t in tasks),
            rate=round(sum(t.postponements for t in tasks) / len(tasks), 2),
        )
        for key, tasks in groups.items()
    ]
    rates.sort(key=lambda r: (-r.rate, -r.tasks, r.key))
    return rates


def _is_hidden(task: dict[str, Any], hidden_label: str) -> bool:
    wanted = hidden_label.casefold()
    return bool(wanted) and any(str(x).casefold() == wanted for x in task.get("labels", []))


@dataclass
class _DueHistory:
    """What the walk over the task snapshots has learned so far."""

    mark: tuple[str, datetime] | None = None  # (external_id, observed_at) of the last one added
    last_due: dict[str, str] = field(default_factory=dict)
    first_seen: dict[str, datetime] = field(default_factory=dict)
    moves: dict[str, int] = field(default_factory=dict)
    recurring: set[str] = field(default_factory=set)

    def copy(self) -> "_DueHistory":
        return _DueHistory(
            self.mark,
            dict(self.last_due),
            dict(self.first_seen),
            dict(self.moves),
            set(self.recurring),
        )

    def add(self, record: Record) -> None:
        for t in record.payload["tasks"]:
            task_id = t["id"]
            self.first_seen.setdefault(task_id, record.observed_at.astimezone(UTC))
            if t.get("recurring"):
                self.recurring.add(task_id)
            due = (t.get("due") or "")[:10]
            if not due:
                continue
            if task_id in self.last_due and due > self.last_due[task_id]:
                self.moves[task_id] = self.moves.get(task_id, 0) + 1
            self.last_due[task_id] = due
        self.mark = (record.external_id, record.observed_at)


# One history per database, of every snapshot but the newest, so a request reads only what was added
# since the last one. The newest is added to a copy each time: the hub edits it in place.
_due_histories: "WeakKeyDictionary[object, _DueHistory]" = WeakKeyDictionary()
_due_history_lock = Lock()


def _due_history(repo: Repository) -> tuple[_DueHistory, Record] | None:
    """The history of all snapshots, and the newest one; None when there is none."""
    # Test doubles without a database get no caching.
    get_bind = getattr(getattr(repo, "session", None), "get_bind", None)
    bind = get_bind() if get_bind else None
    with _due_history_lock:
        history = _due_histories.get(bind) if bind is not None else None
        records: list[Record] = []
        if history is not None and history.mark is not None:
            records = repo.list_records("todoist", "task_snapshot", since=history.mark[1])
        if history and records and (records[0].external_id, records[0].observed_at) == history.mark:
            added = records[1:-1]
        else:
            history = _DueHistory()
            records = repo.list_records("todoist", "task_snapshot")
            added = records[:-1]
        if not records:
            return None
        for record in added:
            history.add(record)
        if bind is not None:
            _due_histories[bind] = history
        everything = history.copy()
    everything.add(records[-1])
    return everything, records[-1]


def get_task_drift(repo: Repository, settings: Settings, clock: Clock) -> TaskDriftResult | None:
    """Per active task: how often its due day moved later, walking the snapshot history.

    A move earlier, a same-day time change and gaining or losing a due date do not count. Tasks
    that are flagged recurring in any snapshot are skipped (completing one moves its date on),
    and tasks missing from the latest snapshot (completed or removed) are not listed. None when
    there is no snapshot yet.
    """
    found = _due_history(repo)
    if found is None:
        return None
    history, newest = found
    observed = newest.observed_at
    latest = newest.payload["tasks"]
    first_seen, moves, recurring = history.first_seen, history.moves, history.recurring
    drifts = [
        TaskDrift(
            id=t["id"],
            content=t["content"],
            due=t.get("due"),
            project_id=t["project_id"],
            labels=list(t.get("labels", [])),
            first_seen=first_seen[t["id"]],
            postponements=moves.get(t["id"], 0),
        )
        for t in latest
        if t["id"] not in recurring and not _is_hidden(t, settings.todoist_hidden_label)
    ]
    drifts.sort(key=lambda d: (-d.postponements, d.first_seen, d.id))
    by_project: dict[str, list[TaskDrift]] = {}
    by_label: dict[str, list[TaskDrift]] = {}
    for d in drifts:
        by_project.setdefault(d.project_id, []).append(d)
        for label in d.labels:
            by_label.setdefault(label, []).append(d)
    observed_at = observed.astimezone(UTC)
    max_age = timedelta(minutes=settings.todoist_max_age_minutes)
    return TaskDriftResult(
        tasks=drifts,
        by_project=_rates(by_project),
        by_label=_rates(by_label),
        as_of=observed_at,
        stale=clock.now() - observed_at > max_age,
    )


TRIAGE_DAYS = 7  # local days after today that triage can move a task to


@dataclass(frozen=True)
class TriageTask:
    id: str
    content: str
    due: str | None
    priority: int
    project_id: str
    labels: list[str]
    suggested: date


@dataclass(frozen=True)
class DayLoad:
    day: date
    event_hours: float  # timed calendar hours on this local day (all-day events count 0)
    task_count: int  # open Todoist tasks due this day


@dataclass(frozen=True)
class TriageShortcuts:
    tomorrow: date
    weekend: date  # next Saturday or Sunday after today
    next_week: date  # next Monday after today


@dataclass(frozen=True)
class FixedItem:
    summary: str
    start: str  # local HH:MM


@dataclass(frozen=True)
class TriageResult:
    tasks: list[TriageTask]
    load: list[DayLoad]  # tomorrow .. TRIAGE_DAYS days ahead
    shortcuts: TriageShortcuts
    as_of: datetime
    stale: bool
    trigger_time: str  # local HH:MM from which the Day screen opens the triage by itself
    tomorrow_first: FixedItem | None  # first timed calendar event tomorrow


def _first_timed_event(
    events: Sequence[dict[str, Any]], day: date, tz: ZoneInfo
) -> FixedItem | None:
    best: tuple[datetime, str] | None = None
    for e in events:
        if e.get("all_day"):
            continue
        try:
            start = datetime.fromisoformat(e["start"])
        except (KeyError, ValueError):
            continue
        start = start.astimezone(tz) if start.tzinfo else start.replace(tzinfo=tz)
        if start.date() == day and (best is None or start < best[0]):
            best = (start, str(e.get("summary", "")))
    return FixedItem(best[1], f"{best[0]:%H:%M}") if best else None


def triage_shortcuts(today: date) -> TriageShortcuts:
    """Tomorrow, the next weekend day and the next Monday, all strictly after `today`."""
    weekday = today.weekday()  # Monday 0 .. Sunday 6
    to_weekend = 1 if weekday == 5 else (5 - weekday) % 7 or 6  # Sat -> Sun, Sun -> next Sat
    return TriageShortcuts(
        tomorrow=today + timedelta(days=1),
        weekend=today + timedelta(days=to_weekend),
        next_week=today + timedelta(days=7 - weekday),
    )


def _event_hours_per_day(
    events: Sequence[dict[str, Any]], days: list[date], tz: ZoneInfo
) -> dict[date, float]:
    hours = dict.fromkeys(days, 0.0)
    for e in events:
        if e.get("all_day"):
            continue
        try:
            start = datetime.fromisoformat(e["start"])
            end = datetime.fromisoformat(e["end"])
        except (KeyError, ValueError):
            continue
        start = start.astimezone(tz) if start.tzinfo else start.replace(tzinfo=tz)
        end = end.astimezone(tz) if end.tzinfo else end.replace(tzinfo=tz)
        for day in days:
            lo = datetime.combine(day, time.min, tzinfo=tz)
            hi = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
            overlap = (min(end, hi) - max(start, lo)).total_seconds()
            if overlap > 0:
                hours[day] += overlap / 3600
    return hours


def get_triage(repo: Repository, settings: Settings, clock: Clock) -> TriageResult | None:
    """Overdue and due-today tasks for the evening triage, with per-day load and a suggestion.

    Hidden-label and recurring tasks are left out of the list. A day's load is its timed
    calendar hours plus the open (non-hidden) tasks due on it; the suggested day is the
    lightest of the next TRIAGE_DAYS days by hours + tasks, earliest on a tie, never today.
    None when there is no task snapshot yet.
    """
    record = repo.latest_record("todoist", "task_snapshot")
    if record is None:
        return None
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    days = [today + timedelta(days=i) for i in range(1, TRIAGE_DAYS + 1)]
    raw = [t for t in record.payload["tasks"] if not _is_hidden(t, settings.todoist_hidden_label)]
    counts = dict.fromkeys(days, 0)
    for t in raw:
        due = (t.get("due") or "")[:10]
        if due and date.fromisoformat(due) in counts:
            counts[date.fromisoformat(due)] += 1
    events = repo.latest_record("gcal", "event_snapshot")
    event_list = events.payload["events"] if events else []
    hours = _event_hours_per_day(event_list, days, tz)
    load = [DayLoad(day=d, event_hours=round(hours[d], 2), task_count=counts[d]) for d in days]
    suggested = min(load, key=lambda x: (x.event_hours + x.task_count, x.day)).day
    due_now = [
        t
        for t in raw
        if not t.get("recurring")
        and (t.get("due") or "")[:10]
        and date.fromisoformat(t["due"][:10]) <= today
    ]
    due_now.sort(key=lambda t: (-t["priority"], t["due"][:10], t["due"], t["content"], t["id"]))
    observed_at = record.observed_at.astimezone(UTC)
    max_age = timedelta(minutes=settings.todoist_max_age_minutes)
    return TriageResult(
        tasks=[
            TriageTask(
                id=t["id"],
                content=t["content"],
                due=t["due"],
                priority=t["priority"],
                project_id=t["project_id"],
                labels=list(t.get("labels", [])),
                suggested=suggested,
            )
            for t in due_now
        ],
        load=load,
        shortcuts=triage_shortcuts(today),
        as_of=observed_at,
        stale=clock.now() - observed_at > max_age,
        trigger_time=settings.triage_time,
        tomorrow_first=_first_timed_event(event_list, today + timedelta(days=1), tz),
    )


@dataclass(frozen=True)
class EventResult:
    id: str
    summary: str
    start: str  # ISO datetime, or ISO date for all-day events
    end: str
    all_day: bool


@dataclass(frozen=True)
class EventListResult:
    events: list[EventResult]  # chronological
    as_of: datetime  # time of the snapshot, timezone-aware UTC
    stale: bool


def _start_instant(event: EventResult) -> datetime:
    """Sort key: all-day dates count as midnight UTC, datetimes without offset as UTC."""
    moment = datetime.fromisoformat(event.start)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def list_events(repo: Repository, settings: Settings, clock: Clock) -> EventListResult | None:
    """Events from the latest Google Calendar snapshot, or None if there is none yet."""
    record = repo.latest_record("gcal", "event_snapshot")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)
    events = [
        EventResult(
            id=e["id"], summary=e["summary"], start=e["start"], end=e["end"], all_day=e["all_day"]
        )
        for e in record.payload["events"]
    ]
    events.sort(key=lambda e: (_start_instant(e), e.summary, e.id))
    max_age = timedelta(minutes=settings.gcal_max_age_minutes)
    return EventListResult(
        events=events, as_of=observed_at, stale=clock.now() - observed_at > max_age
    )


def _dossier_forecast(repo: Repository, now: datetime) -> "list[ForecastHour]":
    from homeserver.dossier import ForecastHour

    records = [
        r
        for r in repo.list_records(
            "weather_forecast", "forecast_snapshot", now - timedelta(hours=36)
        )
        if r.payload.get("model") == "best_match"
    ]
    if not records:
        return []
    hours: list[ForecastHour] = []
    for row in max(records, key=lambda r: r.observed_at).payload.get("hours", []):
        try:
            hours.append(
                ForecastHour(
                    datetime.fromisoformat(row["time"]).replace(tzinfo=UTC),
                    float(row["temp_c"]),
                    float(row["precip_mm"]),
                    float(row["wind_kmh"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return hours


RELATED_MAX = 3
RELATED_WORDS = 6
RELATED_MIN_WORD = 3


def _related_hits(
    repo: Repository, event: EventResult, today: date, tz: ZoneInfo
) -> "tuple[RelatedHit, ...]":
    """Search-index hits for the title words of `event`: not the event itself and no past
    calendar events. Any search failure gives no hits."""
    from homeserver.dossier import RelatedHit, normalise_title
    from homeserver.search.query import search

    words = [w for w in normalise_title(event.summary).split() if len(w) >= RELATED_MIN_WORD]
    if not words:
        return ()
    query = " or ".join(dict.fromkeys(words[:RELATED_WORDS]))
    try:
        with repo.session.begin_nested():  # a failing query must not poison the transaction
            found = search(repo.session, query, None, RELATED_MAX + 10)
    except Exception:
        logger.exception("dossier related search failed")
        return ()
    hits: list[RelatedHit] = []
    for group in found["groups"]:
        for r in group["results"]:
            day = date.fromisoformat(r["day"]) if r["day"] else None
            if str(r["ref"]).startswith(f"{event.id}@"):
                continue
            if group["source"] == "calendar" and (day is None or day < today):
                continue
            hits.append(RelatedHit(r["title"], r["ref"], day, group["source"]))
    return tuple(hits[:RELATED_MAX])


def gcal_history(repo: Repository) -> list[EventResult]:
    """Calendar events kept by the gcal history backfill."""
    return [
        EventResult(
            id=str(p["id"]),
            summary=str(p["summary"]),
            start=str(p["start"]),
            end=str(p["end"]),
            all_day=bool(p["all_day"]),
        )
        for p in (r.payload for r in repo.list_records("gcal", "event_history"))
        if all(k in p for k in ("id", "summary", "start", "end", "all_day"))
    ]


def get_event_dossier(
    repo: Repository, settings: Settings, clock: Clock, event_id: str
) -> "Dossier | None":
    """The dossier for a calendar event, or None when no stored event has that id."""
    from homeserver.dossier import build_dossier

    snapshot = list_events(repo, settings, clock)
    current = snapshot.events if snapshot else []
    history = gcal_history(repo)
    event = next((e for e in current if e.id == event_id), None) or next(
        (e for e in history if e.id == event_id), None
    )
    if event is None:
        return None
    tz = ZoneInfo(settings.timezone)
    dossier = build_dossier(
        event,
        [*history, *current],
        repo.list_people(),
        _dossier_forecast(repo, clock.now()),
        clock,
        tz,
        settings.home_lat,
        settings.home_lon,
    )
    today = clock.now().astimezone(tz).date()
    related = _related_hits(repo, event, today, tz)
    price = _event_price_tag(repo, settings, event, [*history, *current], today, tz)
    return replace(dossier, related=related, price=price)


def _event_price_tag(
    repo: Repository,
    settings: Settings,
    event: EventResult,
    events: "Sequence[EventResult]",
    today: date,
    tz: ZoneInfo,
) -> "PriceTag | None":
    """What events like `event` usually cost (YNAB discretionary spend), or None."""
    from homeserver.price_tags import parse_categories, price_tag, spend_rows

    categories = parse_categories(settings.ynab_discretionary_categories)
    if not categories:
        return None
    rows = spend_rows(r.payload for r in repo.list_records("ynab", "transaction"))
    return price_tag(event.summary, events, rows, categories, today, tz=tz, event_id=event.id)


def away_windows(repo: Repository, settings: Settings, clock: Clock) -> list[AwayWindow]:
    """Trips and long absences from the latest calendar snapshot and the presence history."""
    now = clock.now()
    snapshot = list_events(repo, settings, clock)
    since = now - timedelta(days=settings.away_lookback_days)
    blocks = away_blocks(owner_changes(repo, settings, since), now)
    return detect_away(
        snapshot.events if snapshot else [],
        blocks,
        now,
        settings.away_keyword_list,
        settings.away_min_days,
        settings.away_presence_hours,
        ZoneInfo(settings.timezone),
    )


NEW_LOAN_DAYS = 14  # a loan this young is expected to be on the StoryGraph shelf by now


@dataclass(frozen=True)
class LoanResult:
    id: str
    title: str
    due: date
    overdue: bool  # due before today at home; due today is not overdue
    loan_date: date | None = None
    renewable: bool | None = None
    renewal_reasons: list[str] | None = None
    loan_type: str | None = None  # "loan" or "interlibrary"
    author: str | None = None
    loan_forecast: LoanForecast | None = None  # None when there is no StoryGraph data at all
    # True when a loan from the last NEW_LOAN_DAYS days is on none of the StoryGraph shelves;
    # None when there is no StoryGraph data at all.
    missing_on_storygraph: bool | None = None


@dataclass(frozen=True)
class ReservationResult:
    id: str
    title: str
    state: str  # "ready", "waiting", ...
    pickup_by: date | None
    number_in_queue: int | None = None
    pickup_branch: str | None = None
    reserved_on: date | None = None


@dataclass(frozen=True)
class LibraryResult:
    loans: list[LoanResult]  # soonest due first
    reservations: list[ReservationResult]
    next_due: date | None
    overdue_count: int
    ready_count: int  # reservations ready for pickup
    reservations_total: int
    as_of: datetime  # time of the snapshot, timezone-aware UTC
    stale: bool
    loans_total: int = 0


def _opt_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def get_library(repo: Repository, settings: Settings, clock: Clock) -> LibraryResult | None:
    """Loans and reservations from the latest library snapshot, or None if there is none yet."""
    record = repo.latest_record("library", "library_snapshot")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    book_payloads = [r.payload for r in repo.list_records("storygraph", "book")]
    pace = reading_pace(finished_books(book_payloads)) if book_payloads else None

    def forecast(x: dict[str, Any]) -> LoanForecast | None:
        if not book_payloads:
            return None
        left, known = pages_left(book_payloads, x["title"])
        return forecast_loan(pace, left, known, date.fromisoformat(x["due"]), today)

    def missing(x: dict[str, Any]) -> bool | None:
        if not book_payloads:
            return None
        borrowed = _opt_date(x.get("loan_date"))
        if borrowed is None or (today - borrowed).days > NEW_LOAN_DAYS:
            return False
        return not on_storygraph(book_payloads, x["title"])

    loans = sorted(
        (
            LoanResult(
                loan_forecast=forecast(x),
                missing_on_storygraph=missing(x),
                id=x["id"],
                title=x["title"],
                due=date.fromisoformat(x["due"]),
                overdue=date.fromisoformat(x["due"]) < today,
                loan_date=_opt_date(x.get("loan_date")),
                renewable=x.get("renewable"),
                renewal_reasons=x.get("renewal_reasons"),
                loan_type=x.get("loan_type"),
                author=x.get("author"),
            )
            for x in record.payload["loans"]
        ),
        key=lambda x: (x.due, x.title, x.id),
    )
    reservations = [
        ReservationResult(
            id=r["id"],
            title=r["title"],
            state=r["state"],
            pickup_by=_opt_date(r.get("pickup_by")),
            number_in_queue=r.get("number_in_queue"),
            pickup_branch=r.get("pickup_branch"),
            reserved_on=_opt_date(r.get("reserved_on")),
        )
        for r in record.payload["reservations"]
    ]
    max_age = timedelta(minutes=settings.library_max_age_minutes)
    return LibraryResult(
        loans=loans,
        reservations=reservations,
        next_due=loans[0].due if loans else None,
        overdue_count=sum(1 for x in loans if x.overdue),
        ready_count=sum(1 for r in reservations if r.state == "ready"),
        reservations_total=len(reservations),
        as_of=observed_at,
        stale=clock.now() - observed_at > max_age,
        loans_total=len(loans),
    )


@dataclass(frozen=True)
class PriceHour:
    start: datetime  # start of the hour, timezone-aware
    dkk_per_kwh: float


@dataclass(frozen=True)
class PriceWindow:
    start: datetime
    end: datetime  # exclusive
    average_dkk_per_kwh: float


@dataclass(frozen=True)
class PricesResult:
    day: date
    hours: list[PriceHour]  # sorted by time, in the home zone
    current: PriceHour | None  # the hour containing now, if it is in `hours`
    cheapest: PriceHour | None
    most_expensive: PriceHour | None
    window_hours: int
    cheapest_window: PriceWindow | None
    as_of: datetime  # last successful fetch, timezone-aware UTC
    stale: bool


def cheapest_window(hours: Sequence[PriceHour], n: int) -> PriceWindow | None:
    """The `n` consecutive hours with the lowest average price; the earliest wins ties.

    None when there is no run of `n` back-to-back hours (too little data, or gaps).
    """
    hour = timedelta(hours=1)
    # Compare in UTC: subtracting aware datetimes that share a ZoneInfo uses wall-clock time,
    # which is wrong across a DST change.
    utc = [h.start.astimezone(UTC) for h in hours]
    best: tuple[float, int] | None = None
    for i in range(len(hours) - n + 1):
        if any(b - a != hour for a, b in itertools.pairwise(utc[i : i + n])):
            continue
        average = sum(h.dkk_per_kwh for h in hours[i : i + n]) / n
        if best is None or average < best[0]:
            best = (average, i)
    if best is None:
        return None
    average, i = best
    end = (utc[i + n - 1] + hour).astimezone(hours[i].start.tzinfo)
    return PriceWindow(hours[i].start, end, average)


def get_prices(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    day: date | None,
    window_hours: int,
    back_hours: int | None = None,
) -> PricesResult | None:
    """Hourly spot prices for a home-zone day, or None if no price was ever stored.

    With `back_hours` the range is instead the last `back_hours` hours up to the current hour,
    plus every later hour through the end of tomorrow (home zone); `day` is then today.

    The source may deliver finer periods (15 minutes); those are averaged per hour.
    """
    latest = repo.latest_record("electricity", "spot_price")
    if latest is None:
        return None
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    day = day if day is not None else now.astimezone(tz).date()
    start, end = _day_bounds(day, tz)
    if back_hours is not None:
        this_hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        start = this_hour - timedelta(hours=back_hours)
        end = _day_bounds(day + timedelta(days=1), tz)[1]
    buckets: dict[datetime, list[float]] = {}
    for r in repo.list_records_between(
        "electricity", "spot_price", start.astimezone(UTC), end.astimezone(UTC)
    ):
        hour_start = r.observed_at.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour_start, []).append(float(r.payload["dkk_per_kwh"]))
    hours = [PriceHour(k.astimezone(tz), sum(v) / len(v)) for k, v in sorted(buckets.items())]
    status = repo.get_status("electricity")
    as_of = (
        status.last_success if status is not None and status.last_success is not None else None
    ) or latest.observed_at
    as_of = as_of.astimezone(UTC)
    max_age = timedelta(minutes=settings.electricity_max_age_minutes)
    return PricesResult(
        day=day,
        hours=hours,
        current=next(
            (
                h
                for h in hours
                if h.start.astimezone(UTC) <= now < h.start.astimezone(UTC) + timedelta(hours=1)
            ),
            None,
        ),
        cheapest=min(hours, key=lambda h: (h.dkk_per_kwh, h.start), default=None),
        most_expensive=min(hours, key=lambda h: (-h.dkk_per_kwh, h.start), default=None),
        window_hours=window_hours,
        cheapest_window=cheapest_window(hours, window_hours),
        as_of=as_of,
        stale=now - as_of > max_age,
    )


@dataclass(frozen=True)
class CommuteSample:
    observed_at: datetime  # timezone-aware UTC
    travel_seconds: int
    delay_seconds: int


@dataclass(frozen=True)
class CommuteBucket:
    weekday: int  # 0 = Monday, home zone
    hour: int  # hour of day, home zone
    median_travel_seconds: float
    samples: int


@dataclass(frozen=True)
class CommuteSlot:
    weekday: int  # 0 = Monday, home zone
    slot: int  # 30-minute slot of the day, 0 = 00:00-00:30 ... 47 = 23:30-24:00, home zone
    median_travel_seconds: float
    samples: int


@dataclass(frozen=True)
class CommuteNextTypical:
    """What the next commute window of this direction usually looks like."""

    starts_at: datetime  # timezone-aware UTC, start of the window
    median_travel_seconds: float  # median over all samples in the window's slots
    worst_slot_start: str  # "HH:MM" home zone, the slot with the highest median
    worst_slot_travel_seconds: float
    samples: int


@dataclass(frozen=True)
class CommuteDirection:
    direction: str
    latest: CommuteSample
    typical: list[CommuteBucket]
    worst: CommuteSample
    typical_slots: list[CommuteSlot]
    typical_now: float | None  # median for the weekday-slot of the latest sample (or now)
    typical_now_samples: int
    delta_seconds: float | None  # latest minus typical_now
    age_minutes: int  # age of the latest sample
    live: bool  # latest sample is younger than COMMUTE_LIVE_MINUTES
    verdict: str | None  # learning/normal/slower/much_slower/lighter; None when not live
    next_typical: CommuteNextTypical | None


@dataclass(frozen=True)
class CommuteResult:
    directions: list[CommuteDirection]  # sorted by direction name; only those with data
    as_of: datetime
    stale: bool


COMMUTE_LIVE_MINUTES = 20
COMMUTE_MIN_SLOT_SAMPLES = 5
COMMUTE_SLOWER_SECONDS = 3 * 60
COMMUTE_SLOWER_RATIO = 0.20
COMMUTE_MUCH_SLOWER_SECONDS = 8 * 60
COMMUTE_MUCH_SLOWER_RATIO = 0.40
COMMUTE_LIGHTER_SECONDS = -3 * 60


def commute_slot(local: datetime) -> int:
    return local.hour * 2 + local.minute // 30


def commute_verdict(latest_seconds: float, typical_seconds: float | None, samples: int) -> str:
    """How the drive compares with the usual one for this weekday and half hour."""
    if typical_seconds is None or samples < COMMUTE_MIN_SLOT_SAMPLES:
        return "learning"
    delta = latest_seconds - typical_seconds
    ratio = delta / typical_seconds if typical_seconds > 0 else 0.0
    if delta >= COMMUTE_MUCH_SLOWER_SECONDS and ratio >= COMMUTE_MUCH_SLOWER_RATIO:
        return "much_slower"
    if delta >= COMMUTE_SLOWER_SECONDS and ratio >= COMMUTE_SLOWER_RATIO:
        return "slower"
    if delta <= COMMUTE_LIGHTER_SECONDS:
        return "lighter"
    return "normal"


def _next_typical(
    direction: str,
    windows: tuple[tuple[time, time, str], ...],
    slots: dict[tuple[int, int], list[int]],
    now: datetime,
    tz: ZoneInfo,
    holidays: Collection[date] = (),
) -> CommuteNextTypical | None:
    local_now = now.astimezone(tz)
    candidates = []
    for offset in range(8):
        day = local_now.date() + timedelta(days=offset)
        if day.weekday() >= 5 or day in holidays:
            continue
        for start, end, d in windows:
            if d == direction and datetime.combine(day, end, tzinfo=tz) > local_now:
                candidates.append((datetime.combine(day, start, tzinfo=tz), start, end, day))
    if not candidates:
        return None
    starts, start, end, day = min(candidates, key=lambda c: c[0])
    in_window: dict[int, list[int]] = {}
    for slot_index in range(commute_slot(datetime.combine(day, start)), 48):
        if time(slot_index // 2, slot_index % 2 * 30) >= end:
            break
        values = slots.get((day.weekday(), slot_index))
        if values:
            in_window[slot_index] = values
    if not in_window:
        return None
    worst_index, worst_values = max(
        in_window.items(), key=lambda kv: (statistics.median(kv[1]), -kv[0])
    )
    everything = [v for values in in_window.values() for v in values]
    return CommuteNextTypical(
        starts_at=starts.astimezone(UTC),
        median_travel_seconds=float(statistics.median(everything)),
        worst_slot_start=f"{worst_index // 2:02d}:{worst_index % 2 * 30:02d}",
        worst_slot_travel_seconds=float(statistics.median(worst_values)),
        samples=len(everything),
    )


def get_commute(
    repo: Repository, settings: Settings, clock: Clock, days: int = 14
) -> CommuteResult | None:
    """Drive times of the last `days` days per direction, or None if none was ever stored.

    Per direction: the latest sample, the median travel time per weekday and hour of day and per
    weekday and 30-minute slot (home zone), the slowest sample, the verdict against the usual
    time for the latest sample's slot and the usual time of the next commute window. Samples from
    public holidays do not count towards the typical times (a holiday Monday is not a Monday).
    """
    latest = repo.latest_record("commute", "drive_time")
    if latest is None:
        return None
    tz = ZoneInfo(settings.timezone)
    windows = parse_windows(settings.commute_windows)
    now = clock.now()
    holidays = holiday_days(
        repo.session,
        (now - timedelta(days=days)).astimezone(tz).date(),
        now.astimezone(tz).date() + timedelta(days=8),
    )
    samples: dict[str, list[tuple[datetime, CommuteSample]]] = {}
    for r in repo.list_records("commute", "drive_time", since=now - timedelta(days=days)):
        at = r.observed_at.astimezone(UTC)
        sample = CommuteSample(
            at, int(r.payload["travel_seconds"]), int(r.payload.get("delay_seconds", 0))
        )
        samples.setdefault(str(r.payload["direction"]), []).append((at.astimezone(tz), sample))
    directions = []
    for direction, items in sorted(samples.items()):
        buckets: dict[tuple[int, int], list[int]] = {}
        slots: dict[tuple[int, int], list[int]] = {}
        for local, s in items:
            if local.date() in holidays:
                continue
            buckets.setdefault((local.weekday(), local.hour), []).append(s.travel_seconds)
            slots.setdefault((local.weekday(), commute_slot(local)), []).append(s.travel_seconds)
        newest = max((s for _, s in items), key=lambda s: s.observed_at)
        age_minutes = max(0, int((now - newest.observed_at).total_seconds() // 60))
        live = age_minutes < COMMUTE_LIVE_MINUTES
        ref = (newest.observed_at if live else now).astimezone(tz)
        in_slot = slots.get((ref.weekday(), commute_slot(ref)), [])
        typical_now = float(statistics.median(in_slot)) if in_slot else None
        directions.append(
            CommuteDirection(
                direction=direction,
                latest=newest,
                typical=[
                    CommuteBucket(wd, h, float(statistics.median(v)), len(v))
                    for (wd, h), v in sorted(buckets.items())
                ],
                worst=max(
                    (s for _, s in items),
                    key=lambda s: (s.travel_seconds, -s.observed_at.timestamp()),
                ),
                typical_slots=[
                    CommuteSlot(wd, sl, float(statistics.median(v)), len(v))
                    for (wd, sl), v in sorted(slots.items())
                ],
                typical_now=typical_now,
                typical_now_samples=len(in_slot),
                delta_seconds=(
                    newest.travel_seconds - typical_now if typical_now is not None else None
                ),
                age_minutes=age_minutes,
                live=live,
                verdict=(
                    commute_verdict(newest.travel_seconds, typical_now, len(in_slot))
                    if live
                    else None
                ),
                next_typical=_next_typical(direction, windows, slots, now, tz, holidays),
            )
        )
    status = repo.get_status("commute")
    as_of = (
        status.last_success if status is not None and status.last_success is not None else None
    ) or latest.observed_at
    as_of = as_of.astimezone(UTC)
    max_age = timedelta(minutes=settings.commute_max_age_minutes)
    return CommuteResult(directions=directions, as_of=as_of, stale=now - as_of > max_age)


@dataclass(frozen=True)
class FilmResult:
    title: str
    year: int | None
    rating: float | None  # 0.5-5.0, None when unrated
    rewatch: bool
    watched: date  # home zone
    link: str
    tmdb_id: int | None = None


@dataclass(frozen=True)
class FilmMonth:
    month: int  # 1-12
    count: int


@dataclass(frozen=True)
class WatchlistEntryResult:
    title: str
    year: int | None
    link: str
    services: list[str]  # my services (and free ones when on) carrying it now
    other_services: list[str]  # carried there too, but I do not pay for them
    checked: bool  # the streaming radar looked it up and its data is fresh
    on_shelf: bool
    in_radarr: bool
    tmdb_id: int | None = None
    genres: tuple[str, ...] = ()
    watch: tuple[WatchLink, ...] = ()  # one per service in `services` that can be linked


@dataclass(frozen=True)
class FilmsResult:
    films: list[FilmResult]  # newest first, within the requested window
    monthly_counts: list[FilmMonth]  # entries per month of `year`, months with entries only
    year: int
    average_rating: float | None  # over the rated films in `films`
    as_of: datetime
    stale: bool
    watchlist: list[WatchlistEntryResult]


def jellyfin_web(public_host: str | None) -> str | None:
    """The address a Jellyfin item id is appended to, when the hub knows its public name."""
    return f"https://jellyfin.{public_host}/web/#/details?id=" if public_host else None


class _JellyfinPages:
    """The Jellyfin page of a film, by TMDB id or else by title and year."""

    def __init__(self, repo: Repository, public_host: str | None) -> None:
        self._by_id: dict[int, str] = {}
        self._by_title: dict[tuple[str, int | None], str] = {}
        base = jellyfin_web(public_host)
        if base is None:
            return
        for r in repo.list_records("jellyfin", "film"):
            url = base + r.external_id.removeprefix("jellyfin:")
            if isinstance(r.payload.get("tmdb_id"), int):
                self._by_id[r.payload["tmdb_id"]] = url
            self._by_title[normalize_title(r.payload["title"]), r.payload.get("year")] = url

    def link(self, tmdb_id: object, title: str, year: int | None) -> tuple[WatchLink, ...]:
        url = self._by_id.get(tmdb_id) if isinstance(tmdb_id, int) else None
        url = url or self._by_title.get((normalize_title(title), year))
        return (WatchLink("Jellyfin", url, True),) if url else ()


def _watchlist_entries(
    repo: Repository, settings: Settings, clock: Clock
) -> list[WatchlistEntryResult]:
    """The watchlist, newest first, with where each film can be watched."""
    films = get_watchlist(repo, ZoneInfo(settings.timezone))
    if not films:
        return []
    status = repo.get_status("streaming")
    fresh = (
        status is not None
        and status.last_success is not None
        and clock.now() - status.last_success.astimezone(UTC)
        <= timedelta(minutes=settings.streaming_max_age_minutes)
    )
    radar = {r.external_id: r.payload for r in repo.list_records("streaming", "film_streaming")}
    streaming = radar if fresh else {}
    shelf = SeenFilms((title, year) for title, year, _ in _shelf_films(repo))
    radarr = [
        r.payload
        for r in repo.list_records("arr", "inventory")
        if r.payload.get("service") == "radarr"
    ]
    radarr_ids = {p["tmdb_id"] for p in radarr if isinstance(p.get("tmdb_id"), int)}
    radarr_titles = {normalize_title(p["title"]) for p in radarr}
    jellyfin = _JellyfinPages(repo, settings.public_host)
    entries = []
    for f in films:
        found = streaming.get(f.link, {})
        mine = list(found.get("my_services", []))
        tmdb = found.get("tmdb_id")
        entries.append(
            WatchlistEntryResult(
                title=f.title,
                year=f.year,
                link=f.link,
                services=mine,
                watch=(
                    *jellyfin.link(radar.get(f.link, {}).get("tmdb_id"), f.title, f.year),
                    *watch_links(f.title, mine, found.get("links"), found.get("danish_title")),
                ),
                other_services=[
                    p["name"] for p in found.get("providers", []) if p["name"] not in mine
                ],
                checked=tmdb is not None,
                # which film it is does not go out of date, unlike where it streams
                tmdb_id=radar.get(f.link, {}).get("tmdb_id"),
                genres=tuple(radar.get(f.link, {}).get("genres", [])),
                on_shelf=shelf.seen(f.title, f.year),
                in_radarr=tmdb in radarr_ids
                if tmdb is not None
                else normalize_title(f.title) in radarr_titles,
            )
        )
    return entries


def get_films(
    repo: Repository, settings: Settings, clock: Clock, days: int = 90
) -> FilmsResult | None:
    """Letterboxd diary entries of the last `days` days, or None if none was ever stored."""
    latest = repo.latest_record("letterboxd", "film_watch")
    if latest is None:
        return None
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    year_start = datetime.combine(date(today.year, 1, 1), time.min, tzinfo=tz)
    window_start = now - timedelta(days=days)
    entries = []
    counts: dict[int, int] = {}
    for r in repo.list_records("letterboxd", "film_watch", since=min(year_start, window_start)):
        watched = r.observed_at.astimezone(tz).date()
        if watched.year == today.year:
            counts[watched.month] = counts.get(watched.month, 0) + 1
        if r.observed_at >= window_start:
            rating = r.payload.get("rating")
            entries.append(
                (
                    (watched, r.external_id),
                    FilmResult(
                        title=r.payload["title"],
                        year=r.payload.get("year"),
                        rating=float(rating) if rating is not None else None,
                        rewatch=bool(r.payload.get("rewatch", False)),
                        watched=watched,
                        link=r.payload.get("link") or "",
                        tmdb_id=r.payload.get("tmdb_id"),
                    ),
                )
            )
    entries.sort(key=lambda e: e[0], reverse=True)
    films = [f for _, f in entries]
    ratings = [f.rating for f in films if f.rating is not None]
    status = repo.get_status("letterboxd")
    as_of = (
        status.last_success if status is not None and status.last_success is not None else None
    ) or latest.observed_at
    as_of = as_of.astimezone(UTC)
    max_age = timedelta(minutes=settings.letterboxd_max_age_minutes)
    return FilmsResult(
        films=films,
        monthly_counts=[FilmMonth(m, c) for m, c in sorted(counts.items())],
        year=today.year,
        average_rating=sum(ratings) / len(ratings) if ratings else None,
        as_of=as_of,
        stale=now - as_of > max_age,
        watchlist=_watchlist_entries(repo, settings, clock),
    )


@dataclass(frozen=True)
class WatchlistFilm:
    title: str
    year: int | None
    added: date  # home zone
    link: str


def get_watchlist(repo: Repository, tz: ZoneInfo) -> list[WatchlistFilm]:
    """The imported Letterboxd watchlist, most recently added first (empty if never imported)."""
    records = repo.list_records("letterboxd", "film_watchlist")
    films = [
        (
            r.observed_at,
            r.external_id,
            WatchlistFilm(
                title=r.payload["title"],
                year=r.payload.get("year"),
                added=r.observed_at.astimezone(tz).date(),
                link=r.payload.get("link") or "",
            ),
        )
        for r in records
    ]
    films.sort(key=lambda f: (f[0], f[1]), reverse=True)
    return [f for _, _, f in films]


@dataclass(frozen=True)
class StreamingFilm:
    title: str
    year: int | None
    link: str  # Letterboxd URI
    available_since: date
    services: list[str]  # my services (and free ones when on) carrying it, by name
    tmdb_id: int | None = None
    genres: tuple[str, ...] = ()
    watch: tuple[WatchLink, ...] = ()


def get_now_streaming(
    repo: Repository, today: date, since_days: int = 30, public_host: str | None = None
) -> list[StreamingFilm]:
    """Watchlist films that became free to the owner in the last `since_days`, newest first.

    Only films with an `available_since` (in my set today) and still on the watchlist appear.
    """
    on_list = {r.payload.get("link") for r in repo.list_records("letterboxd", "film_watchlist")}
    films: list[StreamingFilm] = []
    jellyfin = _JellyfinPages(repo, public_host)
    for r in repo.list_records("streaming", "film_streaming"):
        raw = r.payload.get("available_since")
        if not raw or r.external_id not in on_list:
            continue
        since = date.fromisoformat(raw)
        if (today - since).days > since_days:
            continue
        films.append(
            StreamingFilm(
                title=r.payload["title"],
                year=r.payload.get("year"),
                link=r.external_id,
                available_since=since,
                tmdb_id=r.payload.get("tmdb_id"),
                genres=tuple(r.payload.get("genres", [])),
                services=list(r.payload.get("my_services", [])),
                watch=(
                    *jellyfin.link(
                        r.payload.get("tmdb_id"), r.payload["title"], r.payload.get("year")
                    ),
                    *watch_links(
                        r.payload["title"],
                        list(r.payload.get("my_services", [])),
                        r.payload.get("links"),
                        r.payload.get("danish_title"),
                    ),
                ),
            )
        )
    films.sort(key=lambda f: (f.available_since, f.title), reverse=True)
    return films


@dataclass(frozen=True)
class StreamingNowResult:
    films: list[StreamingFilm]
    as_of: datetime
    stale: bool


def get_streaming_now(repo: Repository, settings: Settings, clock: Clock) -> StreamingNowResult:
    """`get_now_streaming` for today in the home time zone, plus the source's freshness."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    status = repo.get_status("streaming")
    as_of = status.last_success.astimezone(UTC) if status and status.last_success else now
    stale = (
        status is None
        or status.last_success is None
        or now - as_of > timedelta(minutes=settings.streaming_max_age_minutes)
    )
    films = get_now_streaming(repo, today, public_host=settings.public_host)
    return StreamingNowResult(films=films, as_of=as_of, stale=stale)


@dataclass(frozen=True)
class ReadingItem:
    id: str
    title: str
    url: str | None
    domain: str | None
    saved_at: datetime
    progress: float
    liked: bool
    archived: bool
    tags: list[str]
    folder: str  # folder slug
    offline: bool = False  # a local copy of the page is stored (see sources/instapaper/archive.py)


@dataclass(frozen=True)
class ReadingFolder:
    slug: str
    title: str
    count: int  # saved items in the folder
    unread: int  # of those, not archived


@dataclass(frozen=True)
class OfflineSummary:
    saved: int  # bookmarks with a local copy
    total: int  # all bookmarks, including ones gone from Instapaper
    rescued: int  # gone from Instapaper but the local copy is kept


@dataclass(frozen=True)
class ReadingListResult:
    folders: list[ReadingFolder]
    items: list[ReadingItem]  # newest saved first, after the folder / unread filters
    unread_total: int  # all unread items, regardless of filters
    oldest_unread: datetime | None
    as_of: datetime | None  # None when nothing was ever fetched
    stale: bool
    offline: OfflineSummary = OfflineSummary(0, 0, 0)
    rescued: list[ReadingItem] = field(default_factory=list)  # gone upstream, copy kept


def _is_unread(payload: dict[str, Any]) -> bool:
    return not payload.get("archived") and payload.get("folder") != "archive"


def _domain(url: str | None) -> str | None:
    host = urlsplit(url).hostname if url else None
    return host.removeprefix("www.") if host else None


def _reading_item(
    external_id: str, p: dict[str, Any], saved: datetime, slug: str, copies: set[int]
) -> ReadingItem:
    return ReadingItem(
        id=external_id,
        title=p.get("title") or p.get("url") or "(untitled)",
        url=p.get("url"),
        domain=_domain(p.get("url")),
        saved_at=saved,
        progress=float(p.get("progress") or 0.0),
        liked=bool(p.get("liked")),
        archived=bool(p.get("archived")),
        tags=list(p.get("tags") or []),
        folder=slug,
        offline=external_id.isdigit() and int(external_id) in copies,
    )


def get_reading_list(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    folder: str | None = None,
    unread_only: bool = False,
) -> ReadingListResult:
    """Saved Instapaper bookmarks (gone ones hidden), optionally of one folder / unread only."""
    all_records = repo.list_records("instapaper", "bookmark")
    copies = repo.list_archive_copies()
    records = [r for r in all_records if not r.payload.get("gone")]
    titles: dict[str, str] = {}
    counts: dict[str, list[int]] = {}
    items: list[ReadingItem] = []
    unread_dates: list[datetime] = []
    for r in records:
        p = r.payload
        slug = p.get("folder", "")
        titles[slug] = p.get("folder_title") or slug
        unread = _is_unread(p)
        c = counts.setdefault(slug, [0, 0])
        c[0] += 1
        saved = datetime.fromisoformat(p["saved_at"])
        if unread:
            c[1] += 1
            unread_dates.append(saved)
        if (folder is not None and slug != folder) or (unread_only and not unread):
            continue
        items.append(_reading_item(r.external_id, p, saved, slug, copies))
    items.sort(key=lambda i: (i.saved_at, i.id), reverse=True)
    rescued = [
        _reading_item(
            r.external_id,
            r.payload,
            datetime.fromisoformat(r.payload["saved_at"]),
            r.payload.get("folder", ""),
            copies,
        )
        for r in all_records
        if r.payload.get("gone") and r.external_id.isdigit() and int(r.external_id) in copies
    ]
    rescued.sort(key=lambda i: (i.saved_at, i.id), reverse=True)
    offline = OfflineSummary(
        saved=sum(
            1 for r in all_records if r.external_id.isdigit() and int(r.external_id) in copies
        ),
        total=len(all_records),
        rescued=len(rescued),
    )

    def folder_order(slug: str) -> tuple[int, str]:
        return (0 if slug == "unread" else 2 if slug == "archive" else 1, titles[slug].lower())

    folders = [
        ReadingFolder(slug, titles[slug], counts[slug][0], counts[slug][1])
        for slug in sorted(counts, key=folder_order)
    ]
    as_of: datetime | None = None
    if records:
        status = repo.get_status("instapaper")
        as_of = (
            status.last_success if status is not None and status.last_success is not None else None
        ) or max(r.observed_at for r in records)
        as_of = as_of.astimezone(UTC)
    max_age = timedelta(minutes=settings.instapaper_max_age_minutes)
    return ReadingListResult(
        folders=folders,
        items=items,
        unread_total=len(unread_dates),
        oldest_unread=min(unread_dates) if unread_dates else None,
        as_of=as_of,
        stale=as_of is not None and clock.now() - as_of > max_age,
        offline=offline,
        rescued=rescued,
    )


@dataclass(frozen=True)
class BookResult:
    title: str
    authors: list[str]
    rating: float | None  # 0.25-5.0, None when unrated
    finished: date | None  # last date read; None while still reading


@dataclass(frozen=True)
class BooksResult:
    currently_reading: list[BookResult]
    recently_finished: list[BookResult]  # newest first, within the requested window
    average_rating: float | None  # over the rated books in `recently_finished`
    as_of: datetime  # last successful StoryGraph import


def _book(payload: dict[str, Any]) -> BookResult:
    rating = payload.get("rating")
    return BookResult(
        title=payload["title"],
        authors=list(payload.get("authors") or []),
        rating=float(rating) if rating is not None else None,
        finished=_opt_date(payload.get("last_date_read")),
    )


def get_books(
    repo: Repository, settings: Settings, clock: Clock, days: int = 90
) -> BooksResult | None:
    """StoryGraph books being read and finished within `days` days, or None if never imported."""
    latest = repo.latest_record("storygraph", "book")
    if latest is None:
        return None
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    cutoff = today - timedelta(days=days)
    reading: list[BookResult] = []
    finished: list[tuple[date, BookResult]] = []
    for r in repo.list_records("storygraph", "book"):
        status = r.payload.get("read_status")
        book = _book(r.payload)
        if status == "currently-reading":
            reading.append(book)
        elif status == "read" and book.finished is not None and book.finished >= cutoff:
            finished.append((book.finished, book))
    finished.sort(key=lambda e: (e[0], e[1].title), reverse=True)
    books = [b for _, b in finished]
    ratings = [b.rating for b in books if b.rating is not None]
    status_row = repo.get_status("storygraph")
    as_of = (
        status_row.last_success
        if status_row is not None and status_row.last_success is not None
        else latest.observed_at
    )
    return BooksResult(
        currently_reading=sorted(reading, key=lambda b: b.title),
        recently_finished=books,
        average_rating=sum(ratings) / len(ratings) if ratings else None,
        as_of=as_of.astimezone(UTC),
    )


@dataclass(frozen=True)
class TasteTitle:
    title: str
    year: int | None = None
    rating: float | None = None
    author: str | None = None
    watched: date | None = None


@dataclass(frozen=True)
class TasteProfile:
    kind: Literal["film", "book"]
    watched: list[TasteTitle] = field(default_factory=list)  # film: every title seen, once each
    favourites: list[TasteTitle] = field(default_factory=list)  # rating >= 4.0, newest first
    disliked: list[TasteTitle] = field(default_factory=list)  # rating <= 2.0, newest first
    recent: list[TasteTitle] = field(default_factory=list)  # latest watches, newest first
    rating_distribution: dict[str, int] = field(default_factory=dict)  # "4.5" -> count
    count: int = 0  # diary entries
    loans: list[TasteTitle] = field(default_factory=list)  # book: current loans
    reservations: list[TasteTitle] = field(default_factory=list)  # book: reservations
    as_of: datetime | None = None
    stale: bool = True


FAVOURITE_MIN = 4.0
DISLIKED_MAX = 2.0
FAVOURITES_CAP = 30
DISLIKED_CAP = 15
RECENT_CAP = 15


def _film_profile(repo: Repository, settings: Settings, clock: Clock) -> TasteProfile:
    tz = ZoneInfo(settings.timezone)
    entries = []
    for r in repo.list_records("letterboxd", "film_watch"):
        rating = r.payload.get("rating")
        entries.append(
            (
                (r.observed_at, r.external_id),
                TasteTitle(
                    title=r.payload["title"],
                    year=r.payload.get("year"),
                    rating=float(rating) if rating is not None else None,
                    watched=r.observed_at.astimezone(tz).date(),
                ),
            )
        )
    if not entries:
        return TasteProfile(kind="film")
    entries.sort(key=lambda e: e[0], reverse=True)
    films = [f for _, f in entries]
    unique: dict[tuple[str, int | None], TasteTitle] = {}
    for f in films:  # newest first: a rewatch keeps its latest entry
        unique.setdefault((f.title, f.year), f)
    titles = list(unique.values())
    distribution: dict[str, int] = {}
    for f in sorted(films, key=lambda f: f.rating or 0):
        if f.rating is not None:
            key = f"{f.rating:.1f}"
            distribution[key] = distribution.get(key, 0) + 1
    status = repo.get_status("letterboxd")
    as_of = (
        status.last_success if status is not None and status.last_success is not None else None
    ) or max(e[0][0] for e in entries)
    as_of = as_of.astimezone(UTC)
    max_age = timedelta(minutes=settings.letterboxd_max_age_minutes)
    return TasteProfile(
        kind="film",
        watched=[TasteTitle(t.title, t.year) for t in titles],
        favourites=[t for t in titles if t.rating is not None and t.rating >= FAVOURITE_MIN][
            :FAVOURITES_CAP
        ],
        disliked=[t for t in titles if t.rating is not None and t.rating <= DISLIKED_MAX][
            :DISLIKED_CAP
        ],
        recent=films[:RECENT_CAP],
        rating_distribution=distribution,
        count=len(films),
        as_of=as_of,
        stale=clock.now() - as_of > max_age,
    )


def _book_profile(repo: Repository, settings: Settings, clock: Clock) -> TasteProfile:
    library = get_library(repo, settings, clock)
    if library is None:
        return TasteProfile(kind="book")
    return TasteProfile(
        kind="book",
        loans=[TasteTitle(title=x.title, author=x.author) for x in library.loans],
        reservations=[TasteTitle(title=r.title) for r in library.reservations],
        as_of=library.as_of,
        stale=library.stale,
    )


def get_taste_profile(
    repo: Repository, settings: Settings, clock: Clock, kind: Literal["film", "book"]
) -> TasteProfile:
    """What the household has watched or read, for recommending something new."""
    if kind == "film":
        return _film_profile(repo, settings, clock)
    if kind == "book":
        return _book_profile(repo, settings, clock)
    raise ValueError(f"unknown kind {kind!r}, expected 'film' or 'book'")


@dataclass(frozen=True)
class DevActivityDay:
    day: date  # home zone
    backlog: int
    ideas: int
    merged_24h: int
    merged_total: int | None  # None for snapshots stored before the running total existed


@dataclass(frozen=True)
class DevActivityResult:
    backlog: int | None  # None while no data has been stored
    ideas: int | None
    merged_24h: int | None
    merged_total: int | None  # all PRs ever merged (running total); None until stored
    as_of: datetime | None
    stale: bool
    history: list[DevActivityDay]  # last value per local day, oldest first


def _merged_total(payload: dict[str, object]) -> int | None:
    value = payload.get("merged_total")
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def _ship_points(repo: Repository, today: date) -> list[DayPoint]:
    rows = repo.list_ship_samples(today - timedelta(days=THROUGHPUT_DAYS))
    return [
        DayPoint(r.sample_date, r.closed_agent, r.queue_length, r.stalled_human, r.avg_children)
        for r in rows
    ]


def get_ship_clock(repo: Repository, clock: Clock) -> ShipClockProjection:
    """Plain-language band for when the approved queue lands, from the stored daily samples.

    Approved ideas without children yet are not stored, so they count as zero here.
    """
    today = clock.now().date()  # samples are keyed by UTC day
    return project_ship(_ship_points(repo, today), today)


def get_ship_what_if(repo: Repository, clock: Clock, ideas: int) -> WhatIf:
    """The band before and after approving `ideas` more ideas; read-only."""
    today = clock.now().date()
    return what_if_ship(_ship_points(repo, today), today, ideas)


def get_agent_yield(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    days: int = 28,
    until: datetime | None = None,
) -> YieldResult:
    """Tokens and shipped counts per agent run for the `days` before `until` (default now)."""
    now = clock.now() if until is None else min(until, clock.now())
    since = now - max(timedelta(days=days), MEDIAN_WINDOW)
    runs = []
    for r in repo.list_records("agent_runs", "agent_run", since=since):
        if r.observed_at >= now:
            continue
        p = r.payload
        end = p.get("end")
        runs.append(
            RunWindow(
                str(p.get("agent", "")),
                datetime.fromisoformat(str(p["start"])),
                datetime.fromisoformat(str(end)) if end else None,
                int(p["exit_code"]) if p.get("exit_code") is not None else None,
            )
        )
    usage: dict[datetime, int] = {}
    for r in repo.list_records("claude_usage", "usage_hour", since=since - timedelta(hours=1)):
        usage[r.observed_at] = usage.get(r.observed_at, 0) + sum(_usage_counts(r.payload).values())
    events = [
        YieldEvent(e.kind, e.number, e.occurred_at, e.needs_human)
        for e in repo.list_ship_events(since)
    ]
    skips = [
        SkipTick(str(r.payload.get("agent", "")), r.observed_at)
        for r in repo.list_records("agent_runs", "agent_skip", since=since)
    ]
    return compute_yield(
        runs,
        [UsageHour(h, n) for h, n in usage.items()],
        events,
        now,
        days,
        ZoneInfo(settings.timezone),
        skips,
    )


def get_agent_gate_budget(repo: Repository, settings: Settings, clock: Clock) -> BudgetVerdict:
    """Traffic-light verdict from the stored hourly Claude usage against the optional limits."""
    now = clock.now()
    hours: dict[datetime, int] = {}
    for r in repo.list_records("claude_usage", "usage_hour", since=now - WEEK):
        c = _usage_counts(r.payload)
        n = c["input"] + c["output"] + c["cache_write"]
        hours[r.observed_at] = hours.get(r.observed_at, 0) + n
    return budget_verdict(
        [UsageBucket(h, n) for h, n in hours.items()],
        now,
        settings.agent_gate_5h_tokens,
        settings.agent_gate_7d_tokens,
    )


def get_dev_activity(
    repo: Repository, settings: Settings, clock: Clock, days: int = 30
) -> DevActivityResult:
    """Latest GitHub dev activity counts plus one point per local day for the last `days` days."""
    latest = repo.latest_record("github", "dev_activity")
    if latest is None:
        return DevActivityResult(None, None, None, None, None, True, [])
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    first_day = today - timedelta(days=days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=tz)
    per_day: dict[date, DevActivityDay] = {}
    for r in repo.list_records("github", "dev_activity", since=since):  # oldest first
        day = r.observed_at.astimezone(tz).date()
        per_day[day] = DevActivityDay(
            day,
            int(r.payload["backlog"]),
            int(r.payload["ideas"]),
            int(r.payload["merged_24h"]),
            _merged_total(r.payload),
        )
    status = repo.get_status("github")
    as_of = (
        status.last_success if status is not None and status.last_success is not None else None
    ) or latest.observed_at
    as_of = as_of.astimezone(UTC)
    max_age = timedelta(minutes=settings.github_max_age_minutes)
    return DevActivityResult(
        backlog=int(latest.payload["backlog"]),
        ideas=int(latest.payload["ideas"]),
        merged_24h=int(latest.payload["merged_24h"]),
        merged_total=_merged_total(latest.payload),
        as_of=as_of,
        stale=now - as_of > max_age,
        history=[per_day[d] for d in sorted(per_day)],
    )


@dataclass(frozen=True)
class BudgetCategory:
    name: str
    budgeted: float
    activity: float
    remaining: float
    overspent: bool


@dataclass(frozen=True)
class BudgetGroup:
    name: str
    budgeted: float
    activity: float
    remaining: float
    categories: list[BudgetCategory]


@dataclass(frozen=True)
class BudgetAccount:
    name: str
    type: str
    balance: float
    on_budget: bool


@dataclass(frozen=True)
class BudgetScheduled:
    date: str  # ISO date of the next occurrence
    amount: float
    category: str | None


@dataclass(frozen=True)
class BudgetSummary:
    currency: str | None
    month: str | None  # YYYY-MM of the stored categories
    day_of_month: int
    days_in_month: int
    month_share: float  # how far through the month we are, 0-1
    budgeted: float
    spent: float
    spent_share: float | None  # share of the budget spent, None without a budget
    groups: list[BudgetGroup]
    accounts: list[BudgetAccount]
    scheduled: list[BudgetScheduled]  # next 14 days, soonest first
    as_of: datetime | None
    stale: bool


_BUDGET_IGNORED_GROUPS = {"Internal Master Category", "Credit Card Payments"}
BUDGET_SCHEDULED_DAYS = 14


def get_budget_summary(repo: Repository, settings: Settings, clock: Clock) -> BudgetSummary:
    """Aggregates from the stored YNAB data. Never includes transactions, payees or memos."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    status = repo.get_status("ynab")
    as_of = status.last_success.astimezone(UTC) if status and status.last_success else None
    settings_record = repo.latest_record("ynab", "budget")
    currency = settings_record.payload.get("currency") if settings_record else None

    categories = repo.list_records("ynab", "category")
    month: str | None = None
    groups: dict[str, list[BudgetCategory]] = {}
    if categories:
        latest = categories[-1]  # oldest first; one run shares one observed_at
        month = str(latest.payload["month"])[:7]
        for r in categories:
            p = r.payload
            if r.observed_at != latest.observed_at or p["group"] in _BUDGET_IGNORED_GROUPS:
                continue
            remaining = float(p["balance"])
            groups.setdefault(str(p["group"]), []).append(
                BudgetCategory(
                    str(p["name"]),
                    float(p["budgeted"]),
                    float(p["activity"]),
                    remaining,
                    remaining < 0,
                )
            )
    out_groups = [
        BudgetGroup(
            name,
            round(sum(c.budgeted for c in cats), 2),
            round(sum(c.activity for c in cats), 2),
            round(sum(c.remaining for c in cats), 2),
            cats,
        )
        for name, cats in groups.items()
    ]
    budgeted = round(sum(g.budgeted for g in out_groups), 2)
    spent = round(-sum(g.activity for g in out_groups), 2)

    accounts = [
        BudgetAccount(
            str(r.payload["name"]),
            str(r.payload["type"]),
            float(r.payload["balance"]),
            bool(r.payload["on_budget"]),
        )
        for r in repo.list_records("ynab", "account")
        if not r.payload.get("deleted") and not r.payload.get("closed")
    ]
    last_day = today + timedelta(days=BUDGET_SCHEDULED_DAYS)
    scheduled = sorted(
        (
            BudgetScheduled(
                str(r.payload["date_next"]), float(r.payload["amount"]), r.payload.get("category")
            )
            for r in repo.list_records("ynab", "scheduled")
            if not r.payload.get("deleted")
            and today.isoformat() <= str(r.payload["date_next"]) <= last_day.isoformat()
        ),
        key=lambda s: s.date,
    )
    max_age = timedelta(minutes=settings.ynab_max_age_minutes)
    return BudgetSummary(
        currency=str(currency) if currency else None,
        month=month,
        day_of_month=today.day,
        days_in_month=days_in_month,
        month_share=round(today.day / days_in_month, 3),
        budgeted=budgeted,
        spent=spent,
        spent_share=round(spent / budgeted, 3) if budgeted > 0 else None,
        groups=out_groups,
        accounts=accounts,
        scheduled=scheduled,
        as_of=as_of,
        stale=as_of is None or now - as_of > max_age,
    )


INFLATION_HEADLINE_CODE = "000000"  # PRIS01 total; map `Headline=000000` to get the headline


@dataclass(frozen=True)
class PersonalInflationResult:
    inflation: PersonalInflation
    attribution: str
    as_of: datetime | None  # last successful price-index fetch
    stale: bool


def get_personal_inflation(
    repo: Repository, settings: Settings, clock: Clock
) -> PersonalInflationResult:
    """Own price index from trailing-12-month YNAB category-group aggregates (no payees) and
    the stored PRIS01 sub-indices; empty states when the mapping or data is missing."""
    now = clock.now()
    status = repo.get_status("inflation")
    as_of = status.last_success.astimezone(UTC) if status and status.last_success else None
    stale = as_of is None or now - as_of > timedelta(minutes=settings.inflation_max_age_minutes)

    def done(result: PersonalInflation) -> PersonalInflationResult:
        return PersonalInflationResult(result, INFLATION_ATTRIBUTION, as_of, stale)

    try:
        mapping = parse_category_map(settings.inflation_category_map)
    except ValueError:
        mapping = {}
    if not mapping:
        return done(
            PersonalInflation(
                "no_mapping",
                None,
                None,
                None,
                [],
                None,
                [],
                "No budget-to-price-index mapping set.",
            )
        )

    series: dict[str, dict[str, float]] = {}
    headline: dict[str, float] = {}
    for r in repo.list_records("inflation", "pris"):
        p = r.payload
        if p.get("index") is None:
            continue
        target = (
            headline
            if p.get("code") == INFLATION_HEADLINE_CODE
            else series.setdefault(str(p["group"]), {})
        )
        target[str(p["period"])] = float(p["index"])

    spend: dict[str, float] = {}
    budgeted: dict[tuple[str, str], float] = {}
    months: list[str] = []
    rows = [
        (str(r.payload["month"])[:7], r.payload)
        for r in repo.list_records("ynab", "category")
        if r.payload["group"] in mapping and r.payload["group"] not in _BUDGET_IGNORED_GROUPS
    ]
    if rows:
        last = max(m for m, _ in rows)
        months = [month_back(last, n) for n in range(12)]
        for m, p in rows:
            group = str(p["group"])
            if m in months:
                spend[group] = spend.get(group, 0.0) - float(p["activity"])
            if m in (last, month_back(last, 12)):
                budgeted[(group, m)] = budgeted.get((group, m), 0.0) + float(p["budgeted"])
        first, final = month_back(last, 12), last
        categories = [
            CategoryInput(g, round(s, 2), budgeted.get((g, first)), budgeted.get((g, final)))
            for g, s in spend.items()
        ]
    else:
        categories = []
    ends = [max(s) for g, s in series.items() if spend.get(g, 0) > 0 and s]
    end = min(ends) if ends else None
    return done(personal_inflation(categories, series, headline or None, end))


@dataclass(frozen=True)
class ActivityOut:
    id: int
    name: str
    type: str
    started_at: datetime  # timezone-aware UTC
    distance_m: int
    duration_s: int
    calories: int | None
    avg_hr: int | None


@dataclass(frozen=True)
class ActivitiesResult:
    activities: list[ActivityOut]  # newest first
    as_of: datetime | None  # last successful Garmin fetch, None before the first
    stale: bool


def get_activities(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    days: int = 30,
    type: str | None = None,
    limit: int = 100,
) -> ActivitiesResult:
    """Garmin activities of the last `days` local days, newest first, optionally of one type."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    first_day = now.astimezone(tz).date() - timedelta(days=days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=tz)
    rows = [
        r
        for r in repo.list_records("garmin", "activity", since=since)
        if type is None or r.payload.get("type") == type
    ]
    rows.sort(key=lambda r: r.observed_at, reverse=True)
    activities = [
        ActivityOut(
            id=int(r.payload["id"]),
            name=str(r.payload["name"]),
            type=str(r.payload["type"]),
            started_at=r.observed_at,
            distance_m=int(r.payload["distance_m"]),
            duration_s=int(r.payload["duration_s"]),
            calories=_opt_int(r.payload.get("calories")),
            avg_hr=_opt_int(r.payload.get("avg_hr")),
        )
        for r in rows[:limit]
    ]
    status = repo.get_status("garmin")
    as_of = status.last_success.astimezone(UTC) if status and status.last_success else None
    stale = as_of is None or now - as_of > timedelta(minutes=settings.garmin_max_age_minutes)
    return ActivitiesResult(activities, as_of, stale)


@dataclass(frozen=True)
class SleepDay:
    day: str  # local day, ISO
    sleep_hours: float | None  # None when Garmin has no sleep value for the night


@dataclass(frozen=True)
class SleepResult:
    days: list[SleepDay]  # oldest first, newest last; empty when Garmin has no data
    as_of: datetime | None
    stale: bool


def get_sleep(repo: Repository, settings: Settings, clock: Clock, days: int = 7) -> SleepResult:
    """Garmin sleep hours for the last `days` local days, oldest first; gaps stay None."""
    status = repo.get_status("garmin")
    as_of = status.last_success.astimezone(UTC) if status and status.last_success else None
    now = clock.now()
    stale = as_of is None or now - as_of > timedelta(minutes=settings.garmin_max_age_minutes)
    seconds: dict[str, int | float | None] = {}
    for r in repo.list_records("garmin", "daily_summary"):
        value = r.payload.get("sleep_seconds")
        seconds[r.external_id] = value if isinstance(value, int | float) else None
    if not seconds:
        return SleepResult([], as_of, stale)
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    out = []
    for i in range(days - 1, -1, -1):
        day = (today - timedelta(days=i)).isoformat()
        secs = seconds.get(day)
        out.append(SleepDay(day, round(secs / 3600, 1) if secs is not None else None))
    return SleepResult(out, as_of, stale)


def _opt_int(value: object) -> int | None:
    return int(value) if isinstance(value, int | float) else None


@dataclass(frozen=True)
class GoalProgress:
    id: int
    name: str
    metric: str
    unit: str | None
    period_start: date
    period_end: date
    target: float
    progress: float
    fraction: float
    expected_fraction: float
    projected_total: float
    days_left: int
    status: Status
    stale: bool  # the metric's source has no data yet, so progress shows 0


def get_goal_progress(repo: Repository, settings: Settings, clock: Clock) -> list[GoalProgress]:
    """Progress and pace of every active goal, oldest goal first."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    out = []
    for goal in repo.list_goals():
        metric = METRICS.get(goal.metric)
        if metric is None:  # manual: the sum of the goal's own entries
            progress = sum(e.amount for e in repo.list_goal_entries(goal.id))
            stale = False
            default_unit = None
        elif not metric.has_data(repo):
            progress, stale, default_unit = 0.0, True, metric.unit
        else:
            progress = metric.compute(repo, settings, clock, goal.period_start, goal.period_end)
            stale, default_unit = False, metric.unit
        p = pace(goal.target, progress, goal.period_start, goal.period_end, today)
        out.append(
            GoalProgress(
                id=goal.id,
                name=goal.name,
                metric=goal.metric,
                unit=goal.unit or default_unit,
                period_start=goal.period_start,
                period_end=goal.period_end,
                target=goal.target,
                progress=progress,
                fraction=p.fraction,
                expected_fraction=p.expected_fraction,
                projected_total=p.projected_total,
                days_left=p.days_left,
                status=p.status,
                stale=stale,
            )
        )
    return out


@dataclass(frozen=True)
class SourceStatusResult:
    """Fetch health of one source. Datetimes are timezone-aware UTC."""

    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None
    stale: bool  # never succeeded, or the last success is older than the source's max age


def _utc(value: datetime | None) -> datetime | None:
    return value.astimezone(UTC) if value is not None else None


def get_source_statuses(
    repo: Repository, clock: Clock, sources: Sequence[Source]
) -> list[SourceStatusResult]:
    """Status of each given source, in the given order (sources that never ran included)."""
    now = clock.now()
    results: list[SourceStatusResult] = []
    for source in sources:
        status = repo.get_status(source.name)
        last_success = _utc(status.last_success) if status else None
        # Manual sources (user input, nothing to fetch) are never stale.
        stale = not getattr(source, "manual", False) and (
            last_success is None or now - last_success > timedelta(minutes=source.max_age_minutes)
        )
        results.append(
            SourceStatusResult(
                source=source.name,
                last_success=last_success,
                last_error=status.last_error if status else None,
                last_attempt=_utc(status.last_attempt) if status else None,
                stale=stale,
            )
        )
    return results


logger = logging.getLogger(__name__)

WINDOW_DAYS = 14  # today and 13 days ahead: the calendar snapshot reaches 14 days
PREVIEW_ITEMS = 3

Group = Literal["overdue", "all_day", "timed", "anytime"]
GROUP_ORDER: dict[Group, int] = {"overdue": 0, "all_day": 1, "timed": 2, "anytime": 3}


@dataclass(frozen=True)
class DayItem:
    kind: Literal["event", "task"]
    id: str
    title: str
    group: Group
    start: str | None  # ISO local datetime for timed items, ISO date for all-day/anytime/overdue
    end: str | None
    priority: int | None  # tasks only, 1 (normal) .. 4 (urgent)
    state: Literal["ended", "current", "upcoming"] | None  # timed items on today only
    hub: bool = False  # a task the hub made (Todoist label `hub`)


@dataclass(frozen=True)
class SourceInfo:
    available: bool  # the source has stored data
    as_of: datetime | None
    stale: bool


@dataclass(frozen=True)
class DayResult:
    date: date
    in_window: bool  # outside today..+13 days there is no data, which is not the same as empty
    items: list[DayItem]
    tomorrow_preview: list[DayItem]
    weather: WeatherResult | None  # today only
    sources: dict[str, SourceInfo]


def _local(text: str, tz: ZoneInfo) -> datetime:
    """Parse an ISO datetime into the home zone; a time without offset is already local."""
    moment = datetime.fromisoformat(text)
    return moment.replace(tzinfo=tz) if moment.tzinfo is None else moment.astimezone(tz)


def _day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    return (
        datetime.combine(day, time.min, tzinfo=tz),
        datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz),
    )


def _event_entry(
    e: EventResult, day: date, today: date, now: datetime, tz: ZoneInfo
) -> tuple[tuple[object, ...], DayItem] | None:
    if e.all_day:
        first = date.fromisoformat(e.start[:10])
        last = max(date.fromisoformat(e.end[:10]), first + timedelta(days=1))  # exclusive
        if not first <= day < last:
            return None
        item = DayItem("event", e.id, e.summary, "all_day", e.start, e.end, None, None)
        return (GROUP_ORDER["all_day"], e.summary, e.id), item
    start, end = _local(e.start, tz), _local(e.end, tz)
    effective_end = max(start, end)
    day_start, day_end = _day_bounds(day, tz)
    covers = (
        day_start <= start < day_end
        if effective_end == start
        else start < day_end and effective_end > day_start
    )
    if not covers:
        return None
    state: Literal["ended", "current", "upcoming"] | None = None
    if day == today:
        state = "ended" if now >= effective_end else "current" if now >= start else "upcoming"
    item = DayItem(
        "event", e.id, e.summary, "timed", start.isoformat(), end.isoformat(), None, state
    )
    return (GROUP_ORDER["timed"], start, 0, e.summary, e.id), item


def _task_entry(
    t: TaskResult, day: date, today: date, now: datetime, tz: ZoneInfo
) -> tuple[tuple[object, ...], DayItem] | None:
    if t.due is None:
        return None
    if len(t.due) == 10:  # a date without a time
        due_day = date.fromisoformat(t.due)
        if due_day == day:
            item = DayItem(
                "task",
                t.id,
                t.content,
                "anytime",
                t.due,
                None,
                t.priority,
                None,
                hub="hub" in t.labels,
            )
            return (GROUP_ORDER["anytime"], -t.priority, t.content, t.id), item
        if due_day < today and day == today:
            item = DayItem(
                "task",
                t.id,
                t.content,
                "overdue",
                t.due,
                None,
                t.priority,
                None,
                hub="hub" in t.labels,
            )
            return (GROUP_ORDER["overdue"], due_day, -t.priority, t.content, t.id), item
        return None
    due = _local(t.due, tz)
    if due.date() == day:
        state: Literal["ended", "current", "upcoming"] | None = None
        if day == today:
            state = "ended" if now >= due else "upcoming"
        item = DayItem(
            "task",
            t.id,
            t.content,
            "timed",
            due.isoformat(),
            None,
            t.priority,
            state,
            hub="hub" in t.labels,
        )
        return (GROUP_ORDER["timed"], due, 1, t.content, t.id), item
    if due.date() < today and day == today:
        item = DayItem(
            "task",
            t.id,
            t.content,
            "overdue",
            due.isoformat(),
            None,
            t.priority,
            None,
            hub="hub" in t.labels,
        )
        return (GROUP_ORDER["overdue"], due.date(), -t.priority, t.content, t.id), item
    return None


def _items_for(
    day: date,
    today: date,
    now: datetime,
    tz: ZoneInfo,
    tasks: TaskListResult | None,
    events: EventListResult | None,
) -> list[DayItem]:
    entries: list[tuple[tuple[object, ...], DayItem]] = []
    for e in events.events if events else []:
        try:
            entry = _event_entry(e, day, today, now, tz)
        except ValueError:
            logger.warning("skipping event %s: unreadable date", e.id)
            continue
        if entry:
            entries.append(entry)
    for t in tasks.tasks if tasks else []:
        try:
            task_entry = _task_entry(t, day, today, now, tz)
        except ValueError:
            logger.warning("skipping task %s: unreadable due date", t.id)
            continue
        if task_entry:
            entries.append(task_entry)
    entries.sort(key=lambda entry: entry[0])
    return [item for _, item in entries]


def build_day(
    day: date,
    now: datetime,
    tz: ZoneInfo,
    tasks: TaskListResult | None,
    events: EventListResult | None,
    weather: WeatherResult | None,
    hidden_label: str = "",
) -> DayResult:
    """The merged, ordered timeline of one day from the stored snapshots (pure, no I/O).

    Tasks carrying `hidden_label` (case-insensitive, exact) are left out; blank hides nothing.
    """
    if tasks is not None and hidden_label:
        wanted = hidden_label.casefold()
        visible = [t for t in tasks.tasks if wanted not in (x.casefold() for x in t.labels)]
        tasks = TaskListResult(tasks=visible, as_of=tasks.as_of, stale=tasks.stale)
    local_now = now.astimezone(tz)
    today = local_now.date()
    last = today + timedelta(days=WINDOW_DAYS - 1)
    sources = {
        "weather": SourceInfo(
            weather is not None,
            weather.as_of if weather else None,
            weather.stale if weather else False,
        ),
        "todoist": SourceInfo(
            tasks is not None, tasks.as_of if tasks else None, tasks.stale if tasks else False
        ),
        "gcal": SourceInfo(
            events is not None, events.as_of if events else None, events.stale if events else False
        ),
    }
    if not today <= day <= last:
        return DayResult(day, False, [], [], None, sources)
    items = _items_for(day, today, local_now, tz, tasks, events)
    preview: list[DayItem] = []
    if day + timedelta(days=1) <= last:
        preview = _items_for(day + timedelta(days=1), today, local_now, tz, tasks, events)[
            :PREVIEW_ITEMS
        ]
    return DayResult(day, True, items, preview, weather if day == today else None, sources)


def get_day(repo: Repository, settings: Settings, clock: Clock, day: date | None) -> DayResult:
    """`build_day` over the latest stored snapshots; `day` defaults to today at home."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    return build_day(
        day if day is not None else now.astimezone(tz).date(),
        now,
        tz,
        get_tasks(repo, settings, clock),
        list_events(repo, settings, clock),
        get_current_weather(repo, settings, clock),
        settings.todoist_hidden_label,
    )


DEDUP_WINDOW = timedelta(minutes=10)
UNKNOWN_PROJECT = "unknown"


@dataclass(frozen=True)
class DayCompletions:
    day: date  # local day at home
    count: int
    by_project: dict[str, int]


def get_completion_history(
    repo: Repository, settings: Settings, clock: Clock, days: int
) -> list[DayCompletions]:
    """Completions per local day for the last `days` days (today included), newest first.

    Recorded task_completed events and completions derived from snapshot differences are merged;
    a derived one within 10 minutes of an event for the same task is dropped (the event wins).
    Days without completions are present with a count of 0. Only counts and project ids leave.
    """
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    first = today - timedelta(days=days - 1)
    start = _day_bounds(first, tz)[0]
    end = _day_bounds(today, tz)[1]

    explicit = [
        (r.payload["id"], r.observed_at.astimezone(UTC), r.payload.get("project_id"))
        for r in repo.list_records("todoist", "task_completed", since=start)
    ]
    snapshots = [
        (r.observed_at, list(r.payload["tasks"]))
        for r in repo.list_records("todoist", "task_snapshot", since=start - timedelta(days=1))
    ]
    seen: dict[str, list[datetime]] = {}
    for task_id, at, _ in explicit:
        seen.setdefault(task_id, []).append(at)
    completions = list(explicit)
    for c in completions_from_snapshots(snapshots):
        if not any(abs(c.completed_at - at) <= DEDUP_WINDOW for at in seen.get(c.task_id, [])):
            completions.append((c.task_id, c.completed_at, c.project_id))

    counts: dict[date, dict[str, int]] = {first + timedelta(days=n): {} for n in range(days)}
    for _, at, project in completions:
        if not start <= at < end:
            continue
        by_project = counts[at.astimezone(tz).date()]
        key = project or UNKNOWN_PROJECT
        by_project[key] = by_project.get(key, 0) + 1
    return [
        DayCompletions(day, sum(by_project.values()), by_project)
        for day, by_project in sorted(counts.items(), reverse=True)
    ]


LIBRARY_DUE_SOON_DAYS = 3


@dataclass(frozen=True)
class BriefWeather:
    temperature_c: float
    weather_code: int
    wind_kmh: float | None = None
    high_c: float | None = None  # from today's stored observations (home-zone day)
    low_c: float | None = None
    hint: Literal["umbrella", "warm"] | None = None


RAIN_CODES = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99})
RAIN_RECENT_HOURS = 3


@dataclass(frozen=True)
class BriefPower:
    cheapest_start: str  # local HH:MM
    cheapest_end: str
    expensive_now: bool  # now is in the most expensive quartile of today's hours


@dataclass(frozen=True)
class BriefCommute:
    minutes: int
    before: str  # local HH:MM of the first timed event


@dataclass(frozen=True)
class BriefBirthday:
    name: str
    days_until: int


@dataclass(frozen=True)
class BriefItem:
    time: str | None  # local HH:MM; None for all-day events and tasks without a time
    title: str


@dataclass(frozen=True)
class BriefLoan:
    title: str
    due: date
    days_left: int  # negative when overdue


@dataclass(frozen=True)
class BriefResult:
    date: date  # today at home
    weather: BriefWeather | None
    events: list[BriefItem]  # today, all-day first, then by time
    tasks_due: list[BriefItem]  # today, timed first; hidden tasks excluded
    tasks_overdue_count: int
    library_due_soon: list[BriefLoan]  # loans due within 3 days, overdue ones included
    sections_missing: list[str]  # sources without data or with stale data
    power: BriefPower | None = None
    commute: BriefCommute | None = None
    birthdays: list[BriefBirthday] = field(default_factory=list)  # today and the next 3 days
    sky: str | None = None  # tonight's sky line, only when there is something to show
    dossier_lines: list[str] = field(default_factory=list)  # evening: tomorrow's dossier hints
    horizon: "Horizon | None" = None  # None without fresh calendar data
    tripwires: list[str] = field(default_factory=list)  # texts of fired, not yet shown tripwires
    errand_walk: str | None = None  # library errand walk suggestion, only when there is one
    detour: str | None = None  # best drive-home detour line (#1553), only when there is one
    unusual: str | None = None  # 'Unusual for the season: ...', only when today is unusual
    library_event: str | None = None  # best free library event matched to pickups or reading
    library_renew: list[str] = field(default_factory=list)  # behind loans that can be renewed
    unblock: str | None = None  # Sunday only: the Unblock desk line, set by the caller
    parcels: str | None = None  # a parcel is out for delivery (#1883), only when there is one


BIRTHDAY_BRIEF_DAYS = 3


def _brief_weather(
    repo: Repository, tz: ZoneInfo, now: datetime, current: WeatherResult
) -> BriefWeather:
    """Current observation plus today's high/low, wind and a rain/cold hint."""
    day_start, day_end = _day_bounds(now.astimezone(tz).date(), tz)
    temps = [current.temperature_c]
    codes = [current.weather_code]
    try:
        for r in repo.list_records_between(
            "weather", "current", day_start.astimezone(UTC), day_end.astimezone(UTC)
        ):
            temps.append(float(r.payload["temperature_c"]))
            if r.observed_at >= now - timedelta(hours=RAIN_RECENT_HOURS):
                codes.append(int(r.payload["weather_code"]))
    except Exception:
        logger.warning("brief: weather history failed", exc_info=True)
    hint: Literal["umbrella", "warm"] | None = None
    if any(c in RAIN_CODES for c in codes):
        hint = "umbrella"
    elif current.temperature_c < 0:
        hint = "warm"
    return BriefWeather(
        current.temperature_c,
        current.weather_code,
        wind_kmh=current.wind_kmh,
        high_c=max(temps),
        low_c=min(temps),
        hint=hint,
    )


def _brief_power(repo: Repository, settings: Settings, clock: Clock) -> BriefPower | None:
    prices = get_prices(repo, settings, clock, None, 2)
    if prices is None or prices.stale or prices.cheapest_window is None:
        return None
    window = prices.cheapest_window
    expensive = False
    if prices.current is not None and len(prices.hours) >= 4:
        top = sorted((h.dkk_per_kwh for h in prices.hours), reverse=True)[: len(prices.hours) // 4]
        expensive = prices.current.dkk_per_kwh >= top[-1]
    tz = ZoneInfo(settings.timezone)
    note_claim(
        repo,
        "cheapest_hours",
        window.start.astimezone(tz).date(),
        {
            "start": window.start.isoformat(),
            "end": window.end.isoformat(),
            "average_dkk_per_kwh": window.average_dkk_per_kwh,
        },
        "price_hourly",
        clock.now(),
    )
    return BriefPower(window.start.strftime("%H:%M"), window.end.strftime("%H:%M"), expensive)


def _brief_commute(
    repo: Repository, settings: Settings, clock: Clock, first_timed: str | None
) -> BriefCommute | None:
    if first_timed is None:
        return None
    result = get_commute(repo, settings, clock)
    if result is None or result.stale:
        return None
    direction = next((d for d in result.directions if d.direction == "home_to_work"), None)
    if direction is None:
        return None
    now = clock.now().astimezone(ZoneInfo(settings.timezone))
    if direction.latest.observed_at.astimezone(now.tzinfo).date() == now.date():
        seconds = float(direction.latest.travel_seconds)
    else:
        typical = [b.median_travel_seconds for b in direction.typical if b.weekday == now.weekday()]
        if not typical:
            return None
        seconds = float(statistics.median(typical))
    note_claim(
        repo,
        "commute_verdict",
        now.date(),
        {
            "direction": direction.direction,
            "minutes": round(seconds / 60),
            "verdict": direction.verdict,
        },
        direction.direction,
        clock.now(),
    )
    return BriefCommute(round(seconds / 60), first_timed)


def _brief_time(item: DayItem) -> str | None:
    if item.group == "timed" and item.start is not None:
        return item.start[11:16]
    return None


def _brief_sky(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    from homeserver.sky import get_sky_tonight, sky_line  # sky imports this module

    try:
        result = get_sky_tonight(repo, settings, clock)
    except Exception:  # optional garnish: never reported as a missing section
        logger.warning("brief: sky failed", exc_info=True)
        return None
    if result is None:
        return None
    tz = ZoneInfo(settings.timezone)
    note_claim(
        repo,
        "sky_tonight",
        clock.now().astimezone(tz).date(),
        {
            "kind": result.kind,
            "window_start": result.window_start.isoformat(),
            "window_end": result.window_end.isoformat(),
            "cloud_pct": result.cloud_pct,
            "max_kp": result.max_kp,
        },
        "cloud_cover",
        clock.now(),
    )
    return sky_line(result, tz)


def _brief_errand_walk(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    from homeserver.errand_walk import get_errand_walk_text  # errand_walk imports this module

    try:
        return get_errand_walk_text(repo, settings, clock)
    except Exception:  # optional garnish: never reported as a missing section
        logger.warning("brief: errand walk failed", exc_info=True)
        return None


def _brief_parcels(repo: Repository) -> str | None:
    from homeserver.brief import parcel_line  # brief imports this module

    try:
        return parcel_line(
            [
                p.label
                for p in repo.list_parcels()
                if p.status == "out_for_delivery" and not p.archived
            ]
        )
    except Exception:  # optional garnish: never reported as a missing section
        logger.warning("brief: parcels failed", exc_info=True)
        return None


def _brief_detour(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    from homeserver.detour_today import get_detour_line  # detour_today imports this module

    try:
        return get_detour_line(repo, settings, clock)
    except Exception:  # optional garnish: never reported as a missing section
        logger.warning("brief: detour failed", exc_info=True)
        return None


def _brief_horizon(repo: Repository, settings: Settings, clock: Clock) -> "Horizon | None":
    from homeserver.horizon import build_horizon

    snapshot = list_events(repo, settings, clock)
    if snapshot is None or snapshot.stale:
        return None
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    return build_horizon(
        snapshot.events,
        repo.list_people(),
        _safe_library_picks(repo, settings, clock),
        settings,
        today,
    )


EVENING_HOUR = 17


def _brief_unusual(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    for hit in get_unusual(repo, settings, clock, 1):
        if hit.day == today:
            return f"Unusual for the season: {hit.phrase}."
    return None


def _safe_unusual(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    try:
        return _brief_unusual(repo, settings, clock)
    except Exception:
        logger.warning("brief: unusual failed", exc_info=True)
        return None


def _safe_library_picks(repo: Repository, settings: Settings, clock: Clock) -> "list[HorizonPick]":
    from homeserver import library_events  # imports this module, so only at call time

    try:
        return library_events.get_library_horizon_picks(repo, settings, clock)
    except Exception:
        logger.warning("brief: library events failed", exc_info=True)
        return []


def _brief_library_renew(library: "LibraryResult | None") -> list[str]:
    """One line per loan that is behind pace and can be renewed (no known reservation)."""
    out: list[str] = []
    for x in library.loans if library else []:
        fc = x.loan_forecast
        if fc is None or fc.verdict != "behind" or fc.renew_by is None:
            continue
        if x.renewable is not True or any("reserved" in r.lower() for r in x.renewal_reasons or []):
            continue
        out.append(f"{x.title} is behind your reading pace; renew it by {fc.renew_by:%a}.")
    return out


def _safe_library_event(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    from homeserver import library_events

    try:
        return library_events.get_library_event_line(repo, settings, clock)
    except Exception:
        logger.warning("brief: library event failed", exc_info=True)
        return None


def _safe_horizon(repo: Repository, settings: Settings, clock: Clock) -> "Horizon | None":
    try:
        return _brief_horizon(repo, settings, clock)
    except Exception:
        logger.warning("brief: horizon failed", exc_info=True)
        return None


def _safe_dossier_lines(repo: Repository, settings: Settings, clock: Clock) -> list[str]:
    try:
        return _brief_dossier_lines(repo, settings, clock)
    except Exception:
        logger.warning("brief: dossier lines failed", exc_info=True)
        return []


def _brief_dossier_lines(repo: Repository, settings: Settings, clock: Clock) -> list[str]:
    """In the evening: dossier lines for at most two of tomorrow's events (else empty)."""
    from homeserver.brief import dossier_lines

    tz = ZoneInfo(settings.timezone)
    local = clock.now().astimezone(tz)
    if local.hour < EVENING_HOUR:
        return []
    snapshot = list_events(repo, settings, clock)
    tomorrow = (local + timedelta(days=1)).date()
    events = [
        e for e in (snapshot.events if snapshot else []) if e.start[:10] == tomorrow.isoformat()
    ]
    candidates = []
    for e in events:
        dossier = get_event_dossier(repo, settings, clock, e.id)
        if dossier is not None:
            candidates.append((e.summary, dossier))
    return dossier_lines(candidates)


def _safe_tripwire_texts(repo: Repository) -> list[str]:
    try:
        return [t.text for t in repo.list_unshown_tripwires()]
    except Exception:
        logger.warning("brief: tripwires failed", exc_info=True)
        return []


def get_brief(repo: Repository, settings: Settings, clock: Clock) -> BriefResult:
    """Today's data assembled from the existing queries; missing or stale sources are listed."""
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    day = get_day(repo, settings, clock, today)
    library = get_library(repo, settings, clock)
    failed: list[str] = []

    weather = day.weather
    events = [BriefItem(_brief_time(i), i.title) for i in day.items if i.kind == "event"]
    tasks = [i for i in day.items if i.kind == "task"]
    timed = sorted(e.time for e in events if e.time is not None)
    extras: dict[str, Any] = {}
    for name, label, fn in (
        ("power", "electricity", lambda: _brief_power(repo, settings, clock)),
        (
            "commute",
            "commute",
            lambda: _brief_commute(repo, settings, clock, timed[0] if timed else None),
        ),
        ("sky", "sky", lambda: _brief_sky(repo, settings, clock)),
        (
            "birthdays",
            "birthdays",
            lambda: [
                BriefBirthday(b.name, b.days_until)
                for b in upcoming_birthdays(repo, settings, clock, BIRTHDAY_BRIEF_DAYS)
            ],
        ),
    ):
        try:
            extras[name] = fn()
        except Exception:
            logger.warning("brief: %s failed", name, exc_info=True)
            extras[name] = None
            failed.append(label)
    missing = [
        name
        for name, info in (
            ("weather", day.sources["weather"]),
            ("todoist", day.sources["todoist"]),
            ("gcal", day.sources["gcal"]),
            ("library", SourceInfo(library is not None, None, library.stale if library else False)),
        )
        if not info.available or info.stale
    ]
    return BriefResult(
        date=today,
        weather=_brief_weather(repo, tz, clock.now(), weather) if weather else None,
        events=events,
        tasks_due=[BriefItem(_brief_time(i), i.title) for i in tasks if i.group != "overdue"],
        tasks_overdue_count=sum(1 for i in tasks if i.group == "overdue"),
        library_due_soon=[
            BriefLoan(x.title, x.due, (x.due - today).days)
            for x in (library.loans if library else [])
            if (x.due - today).days <= LIBRARY_DUE_SOON_DAYS
        ],
        sections_missing=missing + failed,
        power=extras["power"],
        commute=extras["commute"],
        birthdays=extras["birthdays"] or [],
        sky=extras["sky"],
        errand_walk=_brief_errand_walk(repo, settings, clock),
        detour=_brief_detour(repo, settings, clock),
        parcels=_brief_parcels(repo),
        dossier_lines=_safe_dossier_lines(repo, settings, clock),
        horizon=_safe_horizon(repo, settings, clock),
        tripwires=_safe_tripwire_texts(repo),
        unusual=_safe_unusual(repo, settings, clock),
        library_event=_safe_library_event(repo, settings, clock),
        library_renew=_brief_library_renew(library),
    )


HealthLevel = Literal["warn", "critical"]


@dataclass(frozen=True)
class HealthProblem:
    check: str
    level: HealthLevel
    message: str


@dataclass(frozen=True)
class ServerHealthResult:
    status: Literal["ok", "warn", "critical"]
    problems: list[HealthProblem]
    metrics: dict[str, Any] | None
    as_of: datetime | None
    stale: bool


def _metric_problems(metrics: dict[str, Any], settings: Settings) -> list[HealthProblem]:
    problems: list[HealthProblem] = []
    for disk in metrics.get("disks") or []:
        total, used = disk.get("total_bytes"), disk.get("used_bytes")
        if not total or used is None:
            continue
        percent = used / total * 100
        level: HealthLevel | None = None
        if percent >= settings.health_disk_critical_percent:
            level = "critical"
        elif percent >= settings.health_disk_warn_percent:
            level = "warn"
        if level:
            problems.append(
                HealthProblem(
                    f"disk:{disk['path']}", level, f"Disk {disk['path']} {percent:.0f}% full"
                )
            )
    if settings.backup_dir:
        age = metrics.get("backup_age_minutes")
        if age is None:
            problems.append(HealthProblem("backup", "warn", "No backup found"))
        elif age > settings.health_backup_critical_hours * 60:
            problems.append(HealthProblem("backup", "critical", f"Backup {age / 60:.0f} h old"))
        elif age > settings.health_backup_warn_hours * 60:
            problems.append(HealthProblem("backup", "warn", f"Backup {age / 60:.0f} h old"))
    memory = metrics.get("memory") or {}
    total, available = memory.get("total_bytes"), memory.get("available_bytes")
    if total and available is not None:
        percent = available / total * 100
        if percent < settings.health_memory_warn_percent:
            problems.append(
                HealthProblem("memory", "warn", f"Only {percent:.0f}% memory available")
            )
    return problems


def get_server_health(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> ServerHealthResult:
    """Verdict on the latest host metrics plus source freshness; never None.

    Overall status is the worst problem level. The `server` source itself is judged by the age of
    its metrics, so it is not repeated in the source check.
    """
    now = clock.now()
    latest = repo.latest_record("server", "metrics")
    problems: list[HealthProblem] = []
    metrics: dict[str, Any] | None = None
    as_of: datetime | None = None
    stale = True
    if latest is None:
        problems.append(HealthProblem("metrics", "warn", "no metrics yet"))
    else:
        metrics = latest.payload
        as_of = latest.observed_at.astimezone(UTC)
        stale = now - as_of > timedelta(minutes=settings.server_health_max_age_minutes)
        if stale:
            problems.append(HealthProblem("metrics", "warn", "Server metrics are stale"))
        problems.extend(_metric_problems(metrics, settings))
    archive_run = repo.latest_record("instapaper", "archive_run")
    if archive_run is not None:
        stopped = archive_run.payload.get("stopped")
        if stopped == "disk_low":
            problems.append(
                HealthProblem("archive", "warn", "Archive stopped: free disk space is low")
            )
        elif stopped == "size_cap":
            problems.append(HealthProblem("archive", "warn", "Archive stopped: size cap reached"))
    for s in get_source_statuses(repo, clock, [x for x in sources if x.name != "server"]):
        if s.stale:
            problems.append(
                HealthProblem(f"source:{s.source}", "warn", f"Source {s.source} is stale")
            )
    status: Literal["ok", "warn", "critical"] = "ok"
    if any(p.level == "critical" for p in problems):
        status = "critical"
    elif problems:
        status = "warn"
    return ServerHealthResult(status, problems, metrics, as_of, stale)


def get_box_pet(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> BoxPet:
    """The box pet's meters and mood, from the existing server-health verdict and host metrics.

    No new collectors: the readings come from the latest `server` metrics record. Failed systemd
    units are only used when the metrics carry `failed_units` (a count or a list); otherwise that
    part of the clean meter is unknown. Load is the 1-minute average per CPU core.
    """
    health = get_server_health(repo, settings, clock, sources)
    metrics = health.metrics
    if metrics is None:
        return box_pet(Signals(have_metrics=False))
    age = metrics.get("backup_age_minutes")
    memory = metrics.get("memory") or {}
    mem_total, mem_avail = memory.get("total_bytes"), memory.get("available_bytes")
    load1 = (metrics.get("load") or {}).get("load1")
    failed = metrics.get("failed_units")
    percents = [
        d["used_bytes"] / d["total_bytes"] * 100
        for d in metrics.get("disks") or []
        if d.get("total_bytes") and d.get("used_bytes") is not None
    ]
    return box_pet(
        Signals(
            have_metrics=True,
            backup_age_hours=age / 60 if age is not None else None,
            backup_missing=age is None and bool(settings.backup_dir),
            load_per_core=load1 / (os.cpu_count() or 1) if load1 is not None else None,
            memory_available_percent=(
                mem_avail / mem_total * 100 if mem_total and mem_avail is not None else None
            ),
            failed_units=len(failed) if isinstance(failed, list) else failed,
            max_disk_percent=max(percents) if percents else None,
            metrics_stale=health.stale,
            stale_sources=[
                p.check.removeprefix("source:")
                for p in health.problems
                if p.check.startswith("source:")
            ],
        )
    )


@dataclass(frozen=True)
class FuelDay:
    day: date  # home-zone date
    dkk_per_liter: float


@dataclass(frozen=True)
class FuelResult:
    days: list[FuelDay]  # the last days that have a price, oldest first
    current: FuelDay  # the latest price known (not necessarily today's)
    label: str  # the station the prices come from
    as_of: datetime  # last successful fetch, timezone-aware UTC
    stale: bool


def get_fuel(repo: Repository, settings: Settings, clock: Clock, days: int) -> FuelResult | None:
    """Daily Blyfri 95 prices for the last `days` home-zone days, or None if never stored.

    The feed has no history of its own, so a day only appears once the hub has fetched it.
    """
    latest = repo.latest_record("fuel", "petrol_price")
    if latest is None:
        return None
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    first = now.astimezone(tz).date() - timedelta(days=days - 1)
    since = datetime.combine(first, time.min, tzinfo=tz).astimezone(UTC)
    by_day: dict[date, float] = {}
    for r in repo.list_records("fuel", "petrol_price", since):  # oldest first: the last one wins
        by_day[r.observed_at.astimezone(tz).date()] = float(r.payload["dkk_per_liter"])
    status = repo.get_status("fuel")
    as_of = (
        status.last_success if status is not None and status.last_success is not None else None
    ) or latest.observed_at
    as_of = as_of.astimezone(UTC)
    return FuelResult(
        days=[FuelDay(d, p) for d, p in sorted(by_day.items())],
        current=FuelDay(
            latest.observed_at.astimezone(tz).date(), float(latest.payload["dkk_per_liter"])
        ),
        label=str(latest.payload.get("label", "")),
        as_of=as_of,
        stale=now - as_of > timedelta(minutes=settings.fuel_max_age_minutes),
    )


@dataclass(frozen=True)
class UpcomingBirthday:
    name: str
    date: date  # the day it is observed (28 Feb for a 29 Feb birthday in a non-leap year)
    month: int
    day: int
    days_until: int
    turning: int | None  # None when the birth year is unknown
    notes: str | None
    gift_ideas: list[str]  # open (not done) ideas, oldest first
    person_id: int | None = None


def _birthday_in_year(month: int, day: int, year: int) -> date:
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def upcoming_birthdays(
    repo: Repository, settings: Settings, clock: Clock, within_days: int = 14
) -> list[UpcomingBirthday]:
    """Birthdays within `within_days` days (today is 0), soonest first."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    found: list[UpcomingBirthday] = []
    for p in repo.list_people():
        when = _birthday_in_year(p.birth_month, p.birth_day, today.year)
        if when < today:
            when = _birthday_in_year(p.birth_month, p.birth_day, today.year + 1)
        days_until = (when - today).days
        if days_until > within_days:
            continue
        gifts = [g.text for g in repo.list_gift_ideas(p.id) if not g.done]
        found.append(
            UpcomingBirthday(
                name=p.name,
                date=when,
                month=p.birth_month,
                day=p.birth_day,
                days_until=days_until,
                turning=when.year - p.birth_year if p.birth_year is not None else None,
                notes=p.notes,
                gift_ideas=gifts,
                person_id=p.id,
            )
        )
    return sorted(found, key=lambda b: (b.days_until, b.name))


@dataclass(frozen=True)
class WhatsOnEvent:
    kind: str
    title: str
    venue: str
    start: datetime  # timezone-aware, home zone
    end: datetime | None
    url: str | None
    provider: str
    language: str | None
    three_d: bool | None
    price: float | None
    free: bool  # the source says admission is free (libraries); False when unknown
    seen: bool  # films only: matched in the Letterboxd diary; never hides the showing


@dataclass(frozen=True)
class WhatsOnResult:
    events: list[WhatsOnEvent]  # soonest first
    as_of: datetime
    stale: bool


def get_whats_on(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    day: date | None = None,
    kind: str | None = None,
    venue: str | None = None,
    include_past: bool = False,
) -> WhatsOnResult | None:
    """Stored events, soonest first, or None if the source never stored any.

    `day` (home zone), `kind` and `venue` (case-insensitive, part of the name) combine. Past
    events are left out unless `include_past`. Films get a best-effort `seen` flag.
    """
    records = repo.list_records("whats_on", "event")
    if not records:
        return None
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    needle = venue.strip().casefold() if venue else ""
    watched: SeenFilms | None = None
    events: list[WhatsOnEvent] = []
    for r in records:
        p = r.payload
        start = datetime.fromisoformat(p["start"]).astimezone(tz)
        if not include_past and start < now:
            continue
        if day is not None and start.date() != day:
            continue
        if kind is not None and p["kind"] != kind:
            continue
        if needle and needle not in p["venue"].casefold():
            continue
        seen = False
        if p["kind"] == "film":
            if watched is None:
                watched = SeenFilms(
                    (w.payload["title"], w.payload.get("year"))
                    for w in repo.list_records("letterboxd", "film_watch")
                )
            year = (p.get("extra") or {}).get("year")
            seen = watched.seen(p["title"], year if isinstance(year, int) else None)
        end = p.get("end")
        events.append(
            WhatsOnEvent(
                kind=p["kind"],
                title=p["title"],
                venue=p["venue"],
                start=start,
                end=datetime.fromisoformat(end).astimezone(tz) if end else None,
                url=p.get("url"),
                provider=p.get("provider", ""),
                language=p.get("language"),
                three_d=p.get("three_d"),
                price=p.get("price"),
                free=(p.get("extra") or {}).get("free") is True,
                seen=seen,
            )
        )
    events.sort(key=lambda e: (e.start, e.venue, e.title))
    status = repo.get_status("whats_on")
    as_of = (
        status.last_success
        if status is not None and status.last_success is not None
        else max(r.observed_at for r in records)
    ).astimezone(UTC)
    max_age = timedelta(minutes=settings.whats_on_max_age_minutes)
    return WhatsOnResult(events=events, as_of=as_of, stale=now - as_of > max_age)


ARR_NEW_HOURS = 24
ARR_UPCOMING_DAYS = 7


@dataclass(frozen=True)
class ArrShelfItem:
    service: str  # sonarr or radarr
    title: str
    subtitle: str
    at: datetime | None  # arrived: when the file landed; upcoming: release


@dataclass(frozen=True)
class ArrDiskGuard:
    path: str
    percent: float
    threshold: float
    days_left: float | None  # the runway's estimate until the disk is full; None when unknown


@dataclass(frozen=True)
class ArrShelfResult:
    arrived: list[ArrShelfItem]  # on disk within the last 24 h, newest first
    upcoming: list[ArrShelfItem]  # releases in the next 7 days, soonest first
    downloading: int  # items in the Sonarr and Radarr queues
    disk: ArrDiskGuard | None  # set only when the media volume is at or over the threshold
    as_of: datetime
    stale: bool


def _arr_disk_guard(repo: Repository, settings: Settings, now: datetime) -> ArrDiskGuard | None:
    latest = repo.latest_record("server", "metrics")
    if latest is None:
        return None
    for disk in latest.payload.get("disks") or []:
        total, used = disk.get("total_bytes"), disk.get("used_bytes")
        if disk.get("path") != settings.arr_media_path or not total or used is None:
            continue
        percent = used / total * 100
        if percent < settings.arr_disk_warn_percent:
            return None
        days_left = next(
            (i.days_left for i in disk_items(repo, now) if i.name == f"disk:{disk['path']}"), None
        )
        return ArrDiskGuard(
            path=disk["path"],
            percent=round(percent, 1),
            threshold=settings.arr_disk_warn_percent,
            days_left=days_left,
        )
    return None


def get_arr_shelf(repo: Repository, settings: Settings, clock: Clock) -> ArrShelfResult | None:
    """What Sonarr and Radarr put on the shelf lately, what is coming, and the media disk guard.

    An item counts as new when its file landed within 24 h (its release when the file date is
    unknown). None when the arr source never stored anything.
    """
    calendar = repo.list_records("arr", "calendar")
    queues = repo.list_records("arr", "queue")
    if not calendar and not queues:
        return None
    now = clock.now()
    new_since = now - timedelta(hours=ARR_NEW_HOURS)
    horizon = now + timedelta(days=ARR_UPCOMING_DAYS)
    arrived: list[ArrShelfItem] = []
    upcoming: list[ArrShelfItem] = []
    for r in calendar:
        p = r.payload
        stamp = p.get("file_added") or p.get("release")
        at = datetime.fromisoformat(stamp) if stamp else None
        item = ArrShelfItem(p["service"], p["title"], p.get("subtitle") or "", at)
        if p["state"] == "arrived":
            if at is not None and new_since <= at <= now:
                arrived.append(item)
        elif at is not None and now <= at <= horizon:
            upcoming.append(item)
    arrived.sort(key=lambda i: (i.at or now, i.title), reverse=True)
    upcoming.sort(key=lambda i: (i.at or horizon, i.title))
    status = repo.get_status("arr")
    as_of = (
        status.last_success
        if status is not None and status.last_success is not None
        else max(r.observed_at for r in [*calendar, *queues])
    ).astimezone(UTC)
    return ArrShelfResult(
        arrived=arrived,
        upcoming=upcoming,
        downloading=sum(len(r.payload.get("items") or []) for r in queues),
        disk=_arr_disk_guard(repo, settings, now),
        as_of=as_of,
        stale=now - as_of > timedelta(minutes=settings.arr_max_age_minutes),
    )


@dataclass(frozen=True)
class ShelfTrimResult:
    trim: ShelfTrim
    as_of: datetime
    stale: bool


def get_shelf_trim(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    *,
    progress: Mapping[str, float] | None = None,
    duel_ranks: Mapping[str, int] | None = None,
) -> ShelfTrimResult | None:
    """The titles on the arr shelf worth removing first, scored from your own taste.

    Joins the arr `inventory` records with Jellyfin plays (by TMDB id, else normalised title),
    Letterboxd diary ratings (latest rated entry) and the Letterboxd watchlist (by normalised
    title). `progress` (0..1 per inventory key such as `radarr:12`) and `duel_ranks` (rank per
    inventory key, 1 is best) have no source in the hub yet: callers may pass them and they are
    ignored when absent. None when the arr source never stored an inventory.
    """
    inventory = repo.list_records("arr", "inventory")
    if not inventory:
        return None
    now = clock.now()
    jelly_tmdb: dict[int, dict[str, Any]] = {}
    jelly_title: dict[str, dict[str, Any]] = {}
    for r in repo.list_records("jellyfin", "film"):
        p = r.payload
        if isinstance(p.get("tmdb_id"), int):
            jelly_tmdb[p["tmdb_id"]] = p
        jelly_title[normalize_title(p["title"])] = p
    rated_tmdb: dict[int, float] = {}
    rated_title: dict[str, float] = {}
    for w in sorted(
        repo.list_records("letterboxd", "film_watch", since=now - USAGE_WINDOW),
        key=lambda r: r.observed_at,
    ):
        rating = w.payload.get("rating")
        if rating is None:
            continue
        if isinstance(w.payload.get("tmdb_id"), int):
            rated_tmdb[w.payload["tmdb_id"]] = float(rating)
        rated_title[normalize_title(w.payload["title"])] = float(rating)
    watchlist = {
        normalize_title(r.payload["title"])
        for r in repo.list_records("letterboxd", "film_watchlist")
    }
    titles: list[ShelfTitle] = []
    decided = repo.shelf_hidden_keys(now)
    for r in inventory:
        if r.external_id in decided:
            continue
        p = r.payload
        norm = normalize_title(p["title"])
        tmdb = p.get("tmdb_id")
        film = jelly_tmdb.get(tmdb) if isinstance(tmdb, int) else None
        film = film or jelly_title.get(norm)
        last_played = (
            datetime.fromisoformat(film["last_played"])
            if film and film.get("last_played")
            else None
        )
        titles.append(
            ShelfTitle(
                key=r.external_id,
                title=p["title"],
                service=p["service"],
                size_bytes=int(p.get("size_bytes") or 0),
                added=datetime.fromisoformat(p["added"]) if p.get("added") else None,
                last_played=last_played,
                played=bool(film.get("played")) if film else None,
                tags=frozenset(t for t in p.get("tags") or [] if isinstance(t, int)),
                progress=(progress or {}).get(r.external_id),
                rating=(rated_tmdb.get(tmdb) if isinstance(tmdb, int) else None)
                or rated_title.get(norm),
                on_watchlist=norm in watchlist,
                duel_rank=(duel_ranks or {}).get(r.external_id),
            )
        )
    status = repo.get_status("arr")
    as_of = (
        status.last_success
        if status is not None and status.last_success is not None
        else max(r.observed_at for r in inventory)
    ).astimezone(UTC)
    return ShelfTrimResult(
        trim=shelf_trim(titles, now, settings.shelf_trim_protected_tags()),
        as_of=as_of,
        stale=now - as_of > timedelta(minutes=settings.arr_max_age_minutes),
    )


FILM_NIGHT_DAYS = 7


@dataclass(frozen=True)
class FilmNightItem:
    title: str
    year: int | None
    source: Literal["cinema", "shelf"]
    seen: bool  # played on Jellyfin or logged in the Letterboxd diary
    on_shelf: bool = False  # the film is on the shelf (Jellyfin or a finished Radarr download)
    venue: str | None = None
    start: datetime | None = None
    url: str | None = None


@dataclass(frozen=True)
class FilmNightResult:
    cinema_on_watchlist: list[FilmNightItem]  # screenings in the next 7 days, soonest first
    shelf_on_watchlist: list[FilmNightItem]  # unseen first, then seen
    shelf_other: list[FilmNightItem]  # shelf films not on the watchlist; watched ones are left out
    as_of: datetime
    stale: bool


def _shelf_films(repo: Repository) -> list[tuple[str, int | None, bool]]:
    """(title, year, played) of films on the shelf: Jellyfin, plus finished Radarr downloads.

    A Radarr film whose TMDB id is already on Jellyfin is the same film and not added twice.
    """
    films: list[tuple[str, int | None, bool]] = []
    tmdb_ids: set[int] = set()
    for r in repo.list_records("jellyfin", "film"):
        films.append((r.payload["title"], r.payload.get("year"), bool(r.payload.get("played"))))
        if isinstance(r.payload.get("tmdb_id"), int):
            tmdb_ids.add(r.payload["tmdb_id"])
    known = {(normalize_title(t), y) for t, y, _ in films}
    for r in repo.list_records("arr", "calendar"):
        p = r.payload
        if p.get("service") != "radarr" or p.get("state") != "arrived":
            continue
        tmdb = p.get("tmdb_id")
        if isinstance(tmdb, int):
            if tmdb in tmdb_ids:
                continue
            tmdb_ids.add(tmdb)
        key = (normalize_title(p["title"]), p.get("year"))
        if key in known:
            continue
        films.append((p["title"], p.get("year"), False))
    return films


def get_film_night(repo: Repository, settings: Settings, clock: Clock) -> FilmNightResult | None:
    """Cinema screenings and shelf films worth a film night; None if no source has any data.

    Titles match by normalised title (and year when both sides know it). Missing sources just
    leave their lists empty.
    """
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    horizon = now + timedelta(days=FILM_NIGHT_DAYS)
    events = [
        r.payload for r in repo.list_records("whats_on", "event") if r.payload.get("kind") == "film"
    ]
    shelf = _shelf_films(repo)
    on_shelf = SeenFilms((title, year) for title, year, _ in shelf)
    watchlist = SeenFilms(
        (r.payload["title"], r.payload.get("year"))
        for r in repo.list_records("letterboxd", "film_watchlist")
    )
    if not events and not shelf and not repo.list_records("letterboxd", "film_watchlist"):
        return None
    diary = SeenFilms(
        (w.payload["title"], w.payload.get("year"))
        for w in repo.list_records("letterboxd", "film_watch")
    )

    cinema: list[FilmNightItem] = []
    for p in events:
        start = datetime.fromisoformat(p["start"]).astimezone(tz)
        year = (p.get("extra") or {}).get("year")
        year = year if isinstance(year, int) else None
        if not now <= start <= horizon or not watchlist.seen(p["title"], year):
            continue
        cinema.append(
            FilmNightItem(
                title=p["title"],
                year=year,
                source="cinema",
                seen=diary.seen(p["title"], year),
                on_shelf=on_shelf.seen(p["title"], year),
                venue=p["venue"],
                start=start,
                url=p.get("url"),
            )
        )
    cinema.sort(key=lambda f: (f.seen, not f.on_shelf, f.start or horizon, f.title))

    on_list: list[FilmNightItem] = []
    other: list[FilmNightItem] = []
    for title, year, played in shelf:
        seen = played or diary.seen(title, year)
        item = FilmNightItem(title=title, year=year, source="shelf", seen=seen, on_shelf=True)
        if watchlist.seen(title, year):
            on_list.append(item)
        elif not seen:
            other.append(item)
    on_list.sort(key=lambda f: (f.seen, normalize_title(f.title)))
    other.sort(key=lambda f: normalize_title(f.title))

    as_of = now
    stale = False
    for source, max_minutes in (
        ("whats_on", settings.whats_on_max_age_minutes),
        ("jellyfin", settings.jellyfin_max_age_minutes),
    ):
        status = repo.get_status(source)
        if status is None or status.last_success is None:
            continue
        stamp = status.last_success.astimezone(UTC)
        as_of = min(as_of, stamp)
        stale = stale or now - stamp > timedelta(minutes=max_minutes)
    return FilmNightResult(
        cinema_on_watchlist=cinema,
        shelf_on_watchlist=on_list,
        shelf_other=other,
        as_of=as_of,
        stale=stale,
    )


PRESENT_WINDOW = timedelta(minutes=15)  # phones sleep their Wi-Fi: seen this recently = at home


@dataclass(frozen=True)
class NetworkDevice:
    mac: str
    name: str | None
    known: bool
    ip: str
    hostname: str
    vendor: str | None
    online: bool
    first_seen: datetime
    last_seen: datetime


@dataclass(frozen=True)
class NetworkSummary:
    online: int
    unknown_online: int
    known_online_names: list[str]
    who_is_home: list[str]  # named known devices seen within PRESENT_WINDOW


def list_network_devices(repo: Repository) -> list[NetworkDevice]:
    """All stored devices with the hub's own labels; unknown first, then online, then newest."""
    labels = repo.list_device_labels()
    devices: list[NetworkDevice] = []
    for r in repo.list_records("network", "device"):
        p = r.payload
        label = labels.get(r.external_id)
        devices.append(
            NetworkDevice(
                mac=r.external_id,
                name=label.name if label else None,
                known=label.known if label else False,
                ip=p["ip"],
                hostname=p["hostname"],
                vendor=p.get("vendor"),
                online=bool(p["online"]),
                first_seen=datetime.fromisoformat(p["first_seen"]),
                last_seen=datetime.fromisoformat(p["last_seen"]),
            )
        )
    devices.sort(key=lambda d: (d.known, not d.online, -d.last_seen.timestamp()))
    return devices


def network_summary(devices: Sequence[NetworkDevice], now: datetime) -> NetworkSummary:
    online = [d for d in devices if d.online]
    named = sorted({d.name for d in online if d.known and d.name})
    home = sorted(
        {d.name for d in devices if d.known and d.name and now - d.last_seen <= PRESENT_WINDOW}
    )
    return NetworkSummary(
        online=len(online),
        unknown_online=sum(1 for d in online if not d.known),
        known_online_names=named,
        who_is_home=home,
    )


def new_unknown_devices_since(repo: Repository, since: datetime) -> list[NetworkDevice]:
    """Hook for later notifications (#36): unknown devices first seen at or after `since`."""
    return [d for d in list_network_devices(repo) if not d.known and d.first_seen >= since]


def update_network_device(
    repo: Repository,
    mac: str,
    at: datetime,
    name: str | None,
    known: bool | None,
    name_given: bool,
) -> NetworkDevice | None:
    """Set the hub's own name and/or known flag; None when the MAC was never seen."""
    mac = mac.strip().lower()
    if not any(d.mac == mac for d in list_network_devices(repo)):
        return None
    current = repo.list_device_labels().get(mac)
    new_name = name if name_given else (current.name if current else None)
    new_known = known if known is not None else (current.known if current else False)
    repo.set_device_label(mac, new_name, new_known, at)
    return next(d for d in list_network_devices(repo) if d.mac == mac)


CHECKIN_SOURCE = "checkin"
CHECKIN_MAX_BACKFILL_DAYS = 366


@dataclass(frozen=True)
class CheckinEntry:
    day: date
    mood: int
    energy: int
    note: str | None


@dataclass(frozen=True)
class CheckinsResult:
    entries: list[CheckinEntry]  # newest first
    today: CheckinEntry | None


def _checkin(r: Record) -> CheckinEntry:
    return CheckinEntry(
        day=date.fromisoformat(r.external_id),
        mood=int(r.payload["mood"]),
        energy=int(r.payload["energy"]),
        note=r.payload.get("note"),
    )


def save_checkin(
    repo: Repository,
    now: datetime,
    tz_name: str,
    day: date | None,
    mood: int,
    energy: int,
    note: str | None,
) -> CheckinEntry:
    """Store the check-in of a home-zone day (default today); answering again overwrites it.

    Raises ValueError for a day in the future or more than a year back. The caller commits.
    """
    tz = ZoneInfo(tz_name)
    today = now.astimezone(tz).date()
    when = day or today
    if when > today:
        raise ValueError("date must not be in the future")
    if (today - when).days > CHECKIN_MAX_BACKFILL_DAYS - 1:
        raise ValueError("date must be at most a year back")
    # Today is stamped with the answer time; a backfilled day sits at noon of that day.
    observed = now if when == today else datetime.combine(when, time(12), tzinfo=tz)
    payload: dict[str, Any] = {"mood": mood, "energy": energy}
    if note:
        payload["note"] = note
    repo.upsert_record(Record(CHECKIN_SOURCE, "checkin", when.isoformat(), payload, observed))
    repo.mark_success(CHECKIN_SOURCE, now)
    return CheckinEntry(when, mood, energy, note or None)


def get_checkins(repo: Repository, settings: Settings, clock: Clock, days: int) -> CheckinsResult:
    """Check-ins of the last `days` home-zone days (today included), newest first."""
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    first = today - timedelta(days=days - 1)
    entries = sorted(
        (
            e
            for e in map(_checkin, repo.list_records(CHECKIN_SOURCE, "checkin"))
            if first <= e.day <= today
        ),
        key=lambda e: e.day,
        reverse=True,
    )
    return CheckinsResult(entries, next((e for e in entries if e.day == today), None))


# --- Claude Code token usage -------------------------------------------------------------------

TOKEN_KINDS = ("input", "output", "cache_read", "cache_write")
USAGE_GRANULARITIES = ("hour", "day", "week", "month", "auto")
MAX_USAGE_BUCKETS = 3000

# USD per million tokens (public list prices, an ESTIMATE; real billing may differ, and a
# subscription plan costs nothing per token). A key matches model names that contain it.
DEFAULT_CLAUDE_PRICES: dict[str, ModelPrice] = {
    "opus": ModelPrice(input=5, output=25, cache_read=0.5, cache_write=6.25),
    "opus-4-1": ModelPrice(input=15, output=75, cache_read=1.5, cache_write=18.75),
    "opus-4-2025": ModelPrice(input=15, output=75, cache_read=1.5, cache_write=18.75),
    "sonnet": ModelPrice(input=3, output=15, cache_read=0.3, cache_write=3.75),
    "haiku": ModelPrice(input=1, output=5, cache_read=0.1, cache_write=1.25),
    "haiku-3-5": ModelPrice(input=0.8, output=4, cache_read=0.08, cache_write=1),
}


@dataclass(frozen=True)
class UsageTotals:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    total_tokens: int
    estimated_cost_usd: float  # estimate from the price table; unknown models count as 0
    cost_estimated: bool  # False when some model had no price (cost is then a lower bound)


@dataclass(frozen=True)
class UsageBucketOut:
    start: datetime  # inclusive, timezone-aware
    end: datetime  # exclusive
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    cost_estimated: bool


@dataclass(frozen=True)
class UsageBreakdown:
    key: str  # model or project name
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    cost_estimated: bool


@dataclass(frozen=True)
class UsageKindBreakdown:
    kind: str  # input | output | cache_read | cache_write
    tokens: int
    estimated_cost_usd: float


@dataclass(frozen=True)
class UsageHeadline:
    period_start: datetime
    tokens: int
    estimated_cost_usd: float
    previous_tokens: int  # the whole previous hour/week/month
    previous_estimated_cost_usd: float
    change_tokens_pct: float | None  # None when the previous period is zero
    change_cost_pct: float | None


@dataclass(frozen=True)
class UsageHeadlines:
    this_hour: UsageHeadline
    this_week: UsageHeadline  # weeks start on Monday, home time zone
    this_month: UsageHeadline


@dataclass(frozen=True)
class ClaudeUsageResult:
    granularity: str  # the one used (auto resolved)
    start: datetime
    end: datetime
    buckets: list[UsageBucketOut]
    totals: UsageTotals
    by_model: list[UsageBreakdown]
    by_project: list[UsageBreakdown]
    by_token_kind: list[UsageKindBreakdown]
    headlines: UsageHeadlines


class _UsageAcc:
    def __init__(self) -> None:
        self.tokens = dict.fromkeys(TOKEN_KINDS, 0)
        self.cost = 0.0
        self.priced = True

    def add(self, counts: dict[str, int], cost: float, priced: bool) -> None:
        for k, v in counts.items():
            self.tokens[k] += v
        self.cost += cost
        self.priced = self.priced and priced

    @property
    def total(self) -> int:
        return sum(self.tokens.values())


def _usage_price(model: str, table: dict[str, ModelPrice]) -> ModelPrice | None:
    matches = [k for k in table if k.lower() in model.lower()]
    return table[max(matches, key=len)] if matches else None


def _usage_counts(payload: dict[str, Any]) -> dict[str, int]:
    return {
        "input": int(payload.get("input_tokens", 0)),
        "output": int(payload.get("output_tokens", 0)),
        "cache_read": int(payload.get("cache_read_tokens", 0)),
        "cache_write": int(payload.get("cache_write_tokens", 0)),
    }


def _usage_cost(counts: dict[str, int], price: ModelPrice | None) -> float:
    if price is None:
        return 0.0
    return float(sum(counts[k] * getattr(price, k) for k in TOKEN_KINDS)) / 1_000_000


def _usage_bucket_start(granularity: str, instant: datetime, tz: ZoneInfo) -> datetime:
    if granularity == "hour":
        return instant.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    day = instant.astimezone(tz).date()
    if granularity == "week":
        day -= timedelta(days=day.weekday())
    elif granularity == "month":
        day = day.replace(day=1)
    return datetime.combine(day, time.min, tzinfo=tz)


def _usage_next_start(granularity: str, start: datetime, tz: ZoneInfo) -> datetime:
    if granularity == "hour":
        return start + timedelta(hours=1)
    day = start.astimezone(tz).date()
    if granularity == "day":
        day += timedelta(days=1)
    elif granularity == "week":
        day += timedelta(days=7)
    else:
        day = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return datetime.combine(day, time.min, tzinfo=tz)


def _usage_previous_start(granularity: str, start: datetime, tz: ZoneInfo) -> datetime:
    return _usage_bucket_start(granularity, start - timedelta(hours=1), tz)


def _pct_change(current: float, previous: float) -> float | None:
    return None if previous == 0 else round((current - previous) / previous * 100, 1)


_DEFAULT_USAGE_SPAN = {
    "auto": timedelta(days=7),
    "hour": timedelta(hours=48),
    "day": timedelta(days=30),
    "week": timedelta(days=182),
    "month": timedelta(days=365),
}


def _auto_usage_granularity(span: timedelta) -> str:
    if span <= timedelta(hours=48):
        return "hour"
    if span <= timedelta(days=31):
        return "day"
    if span <= timedelta(days=186):
        return "week"
    return "month"


def get_claude_usage(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    granularity: str = "auto",
    start: datetime | None = None,
    end: datetime | None = None,
) -> ClaudeUsageResult:
    """Claude Code token usage per hour/day/week/month with breakdowns and an ESTIMATED cost.

    `start` is inclusive and is moved back to the start of its bucket, `end` is exclusive; naive
    datetimes are read in the home time zone. Defaults: end = now, start = a span that depends on
    the granularity (auto: 7 days). Days, weeks (Monday first) and months follow home-zone
    midnights. The headlines (this hour/week/month against the previous full one) ignore the window.
    """
    if granularity not in USAGE_GRANULARITIES:
        raise ValueError(f"granularity must be one of {', '.join(USAGE_GRANULARITIES)}")
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    end = now if end is None else end.replace(tzinfo=tz) if end.tzinfo is None else end
    if start is None:
        start = end - _DEFAULT_USAGE_SPAN[granularity]
    elif start.tzinfo is None:
        start = start.replace(tzinfo=tz)
    if start >= end:
        raise ValueError("start must be before end")
    gran = (
        _auto_usage_granularity(end.astimezone(UTC) - start.astimezone(UTC))
        if granularity == "auto"
        else granularity
    )

    first = _usage_bucket_start(gran, start, tz)
    starts = [first]
    while (nxt := _usage_next_start(gran, starts[-1], tz)) < end:
        starts.append(nxt)
        if len(starts) > MAX_USAGE_BUCKETS:
            raise ValueError(f"too many buckets (max {MAX_USAGE_BUCKETS}); use a coarser one")
    edges = [*starts, _usage_next_start(gran, starts[-1], tz)]

    prices = {**DEFAULT_CLAUDE_PRICES, **settings.claude_usage_prices}
    this = {g: _usage_bucket_start(g, now, tz) for g in ("hour", "week", "month")}
    prev = {g: _usage_previous_start(g, this[g], tz) for g in this}
    records = repo.list_records("claude_usage", "usage_hour", since=min(first, *prev.values()))

    buckets = {s: _UsageAcc() for s in starts}
    totals = _UsageAcc()
    models: dict[str, _UsageAcc] = {}
    projects: dict[str, _UsageAcc] = {}
    kind_cost = dict.fromkeys(TOKEN_KINDS, 0.0)
    head = {g: [_UsageAcc(), _UsageAcc()] for g in this}  # [current, previous]
    for r in records:
        at = r.observed_at.astimezone(UTC)
        model = str(r.payload.get("model") or "unknown")
        counts = _usage_counts(r.payload)
        price = _usage_price(model, prices)
        cost = _usage_cost(counts, price)
        for g in this:
            if at >= this[g]:
                head[g][0].add(counts, cost, price is not None)
            elif at >= prev[g]:
                head[g][1].add(counts, cost, price is not None)
        if first <= at < end:
            buckets[_usage_bucket_start(gran, at, tz)].add(counts, cost, price is not None)
            totals.add(counts, cost, price is not None)
            models.setdefault(model, _UsageAcc()).add(counts, cost, price is not None)
            project = str(r.payload.get("project") or "unknown")
            projects.setdefault(project, _UsageAcc()).add(counts, cost, price is not None)
            for k in TOKEN_KINDS:
                kind_cost[k] += counts[k] * getattr(price, k) / 1_000_000 if price else 0.0

    def totals_out(a: _UsageAcc) -> UsageTotals:
        t = a.tokens
        return UsageTotals(
            t["input"], t["output"], t["cache_read"], t["cache_write"], a.total, a.cost, a.priced
        )

    def breakdown(group: dict[str, _UsageAcc]) -> list[UsageBreakdown]:
        rows = sorted(group.items(), key=lambda kv: (-kv[1].total, kv[0]))
        return [
            UsageBreakdown(
                k,
                a.tokens["input"],
                a.tokens["output"],
                a.tokens["cache_read"],
                a.tokens["cache_write"],
                a.total,
                a.cost,
                a.priced,
            )
            for k, a in rows
        ]

    def headline(g: str) -> UsageHeadline:
        cur, old = head[g]
        return UsageHeadline(
            period_start=this[g],
            tokens=cur.total,
            estimated_cost_usd=cur.cost,
            previous_tokens=old.total,
            previous_estimated_cost_usd=old.cost,
            change_tokens_pct=_pct_change(cur.total, old.total),
            change_cost_pct=_pct_change(cur.cost, old.cost),
        )

    return ClaudeUsageResult(
        granularity=gran,
        start=first,
        end=end,
        buckets=[
            UsageBucketOut(
                s,
                e,
                buckets[s].tokens["input"],
                buckets[s].tokens["output"],
                buckets[s].tokens["cache_read"],
                buckets[s].tokens["cache_write"],
                buckets[s].total,
                buckets[s].cost,
                buckets[s].priced,
            )
            for s, e in zip(starts, edges[1:], strict=True)
        ],
        totals=totals_out(totals),
        by_model=breakdown(models),
        by_project=breakdown(projects),
        by_token_kind=[UsageKindBreakdown(k, totals.tokens[k], kind_cost[k]) for k in TOKEN_KINDS],
        headlines=UsageHeadlines(headline("hour"), headline("week"), headline("month")),
    )


USAGE_WINDOW = timedelta(days=400)
SUBSCRIPTION_FRESH = timedelta(days=2)  # subscription records from older runs are ended series


def get_subscriptions(repo: Repository, settings: Settings, clock: Clock) -> SubscriptionsResult:
    """Detected subscriptions with price-change flag and last use, soonest charge first.

    The one query that returns payee names (only for series the detector marked as recurring).
    """
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    status = repo.get_status("ynab")
    as_of = status.last_success.astimezone(UTC) if status and status.last_success else None
    stale = as_of is None or now - as_of > timedelta(minutes=settings.ynab_max_age_minutes)
    newest: dict[str, Record] = {}
    for r in repo.list_records("ynab", "subscription", since=now - SUBSCRIPTION_FRESH):
        newest[r.external_id] = r  # oldest first: the latest run wins
    used = last_used_dates(
        repo.list_records("jellyfin", "film"),
        repo.list_records("letterboxd", "film_watch", since=now - USAGE_WINDOW),
        repo.list_records("instapaper", "bookmark"),
        repo.list_records("library", "library_snapshot", since=now - USAGE_WINDOW),
    )
    items = sorted(
        (build_view(r.payload, today, used) for r in newest.values()),
        key=lambda v: (v.next_charge, v.payee.casefold()),
    )
    return SubscriptionsResult(
        items, round(sum(i.monthly_amount for i in items), 2), cost_line(items), as_of, stale
    )


def get_lumps(repo: Repository, settings: Settings, clock: Clock) -> LumpsResult:
    """Lumpy-month projection from the stored YNAB transactions (categories and dates only)."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    payloads = [r.payload for r in repo.list_records("ynab", "transaction")]
    if not payloads:
        return LumpsResult(
            "no_data", "No YNAB transactions stored yet.", [], 0.0, "No budget history yet."
        )
    rows = transactions_from_payloads(payloads)
    return build_result(detect(rows, today, settings.lumps_min_amount), today)


def _news_candidates(repo: Repository, since: datetime) -> list[BreakingCandidate]:
    return [
        BreakingCandidate(
            r.external_id,
            str(r.payload.get("title", "")),
            str(r.payload.get("source", "")),
            r.observed_at,
        )
        for r in repo.list_records("news", "breaking", since=since)
    ]


def get_breaking_news(repo: Repository, clock: Clock) -> dict[str, Any]:
    """Active breaking items: published within 3 h and not dismissed, newest first."""
    now = clock.now()
    dismissed = repo.news_dismissed_ids(now - DISMISS_TTL)
    return {"items": active_items(_news_candidates(repo, now - ACTIVE_WINDOW), dismissed, now)}


def dismiss_breaking_news(repo: Repository, clock: Clock, ident: str) -> bool:
    """Hide an item for every client for 24 h; False if the item is unknown (repeats are fine)."""
    now = clock.now()
    if ident not in {item_id(c.link) for c in _news_candidates(repo, now - DISMISS_TTL)}:
        return False
    repo.dismiss_news(ident, now, now - DISMISS_TTL)
    return True
