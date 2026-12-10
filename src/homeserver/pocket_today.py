"""Pocket check loader: gathers the stored inputs and applies the pure `pocket_items` rule.

Every source is optional: one without data contributes nothing. The return time is the end of the
last timed calendar event today (the calendar has no location, so every timed event counts as away
from home), else the end of the usual weekday away interval from presence, else 17:00. The typical
departure is the median start of weekday away intervals over the last 30 days, else 08:00; the
card shows from 45 minutes before it.
"""

import logging
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pocket import (
    BirthdayToday,
    BookDue,
    ErrandTask,
    ForecastHour,
    PocketItem,
    pocket_items,
)
from homeserver.presence import away_blocks, owner_changes
from homeserver.queries import get_library, get_tasks, list_events, upcoming_birthdays
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

FALLBACK_DEPARTURE = time(8, 0)
FALLBACK_RETURN = time(17, 0)
SHOW_BEFORE = timedelta(minutes=45)
LOOKBACK_DAYS = 30
FORECAST_MAX_AGE = timedelta(hours=36)


@dataclass(frozen=True)
class PocketResult:
    items: list[PocketItem]
    leave_by: datetime  # typical departure today, aware, home zone
    show_from: datetime  # 45 minutes before leave_by
    return_time: datetime  # when you are guessed to be back, aware, home zone
    leave_by_source: str  # "presence" or "fallback"
    return_time_source: str  # "calendar", "presence" or "fallback"


def _safe[T](default: T, load: Callable[[], T]) -> T:
    try:
        return load()
    except Exception:
        logger.warning("pocket: a source failed", exc_info=True)
        return default


def _median_time(minutes: list[int]) -> time:
    m = int(statistics.median(minutes))
    return time(m // 60, m % 60)


def _usual_away(
    repo: Repository, settings: Settings, now: datetime, tz: ZoneInfo
) -> tuple[time, time] | None:
    """Median (start, end) local times of the first weekday away interval of each recent day."""
    since = now - timedelta(days=LOOKBACK_DAYS)
    blocks = away_blocks(owner_changes(repo, settings, since), now)
    first: dict[date, tuple[datetime, datetime]] = {}
    for start, end in blocks:
        s, e = start.astimezone(tz), end.astimezone(tz)
        if end >= now or s.weekday() >= 5 or s.date() != e.date():
            continue
        first.setdefault(s.date(), (s, e))
    if not first:
        return None
    starts = [s.hour * 60 + s.minute for s, _ in first.values()]
    ends = [e.hour * 60 + e.minute for _, e in first.values()]
    return _median_time(starts), _median_time(ends)


def _calendar_return(
    repo: Repository, settings: Settings, clock: Clock, today: date, tz: ZoneInfo
) -> datetime | None:
    events = list_events(repo, settings, clock)
    ends: list[datetime] = []
    for e in events.events if events else []:
        if e.all_day:
            continue
        start = datetime.fromisoformat(e.start)
        end = datetime.fromisoformat(e.end)
        start = start if start.tzinfo else start.replace(tzinfo=tz)
        end = end if end.tzinfo else end.replace(tzinfo=tz)
        if start.astimezone(tz).date() == today and end > start:
            ends.append(end.astimezone(tz))
    return max(ends) if ends else None


def _forecast(repo: Repository, now: datetime, tz: ZoneInfo) -> list[ForecastHour]:
    records = [
        r
        for r in repo.list_records("weather_forecast", "forecast_snapshot", now - FORECAST_MAX_AGE)
        if r.payload.get("model") == "best_match"
    ]
    if not records:
        return []
    hours: list[ForecastHour] = []
    for row in max(records, key=lambda r: r.observed_at).payload.get("hours", []):
        try:
            at = datetime.fromisoformat(row["time"]).replace(tzinfo=UTC).astimezone(tz)
            hours.append(ForecastHour(at, None, float(row["precip_mm"]), float(row["temp_c"])))
        except (KeyError, TypeError, ValueError):
            continue
    return hours


def get_pocket(repo: Repository, settings: Settings, clock: Clock) -> PocketResult:
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    local_now = now.astimezone(tz)
    today = local_now.date()

    usual = _safe(None, lambda: _usual_away(repo, settings, now, tz))
    leave_time = usual[0] if usual else FALLBACK_DEPARTURE
    leave_by = datetime.combine(today, leave_time, tzinfo=tz)

    calendar_return = _safe(None, lambda: _calendar_return(repo, settings, clock, today, tz))
    if calendar_return is not None:
        return_time, return_source = calendar_return, "calendar"
    elif usual:
        return_time, return_source = datetime.combine(today, usual[1], tzinfo=tz), "presence"
    else:
        return_time, return_source = datetime.combine(today, FALLBACK_RETURN, tzinfo=tz), "fallback"

    def books() -> list[BookDue]:
        library = get_library(repo, settings, clock)
        return [BookDue(x.title, x.due) for x in library.loans] if library else []

    def birthdays() -> list[BirthdayToday]:
        return [
            BirthdayToday(b.name, idea)
            for b in upcoming_birthdays(repo, settings, clock, 0)
            for idea in b.gift_ideas
        ]

    def errands() -> list[ErrandTask]:
        tasks = get_tasks(repo, settings, clock)
        label = settings.pocket_errand_label.casefold()
        hidden = settings.todoist_hidden_label.casefold()
        found: list[ErrandTask] = []
        for t in tasks.tasks if tasks else []:
            labels = {x.casefold() for x in t.labels}
            if label and label in labels and not (hidden and hidden in labels):
                found.append(ErrandTask(t.content))
        return found

    items = pocket_items(
        local_now,
        return_time,
        _safe([], books),
        _safe([], lambda: _forecast(repo, now, tz)),
        _safe([], birthdays),
        _safe([], errands),
        settings.pocket_always_list,
    )
    return PocketResult(
        items=items,
        leave_by=leave_by,
        show_from=leave_by - SHOW_BEFORE,
        return_time=return_time,
        leave_by_source="presence" if usual else "fallback",
        return_time_source=return_source,
    )
