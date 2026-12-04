"""Bridge days (klemmedage): workdays worth taking off, free in the calendar.

A bridge day is a workday squeezed between a public holiday and a weekend (the `daykind`
definition). Taking it off joins the days off around it into one block; `days_off` is the
length of that block, e.g. a Thursday holiday plus its Friday gives four days with the weekend.
The calendar snapshot only reaches `DAYS_AHEAD` days, so later days count as free and are
flagged `calendar_checked=False`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import DayKind, day_kind, known_holidays
from homeserver.queries import list_events
from homeserver.sources.gcal.source import DAYS_AHEAD
from homeserver.store.repo import Repository

HORIZON_DAYS = 366  # the next 12 months
LINE_WITHIN_DAYS = 56  # the Day-screen line only shows bridge days within 8 weeks
REVIEW_TOP = 3


@dataclass(frozen=True)
class BridgeDay:
    day: date
    days_off: int  # consecutive days off with this day taken off
    block_start: date
    block_end: date
    calendar_checked: bool  # False when the day is beyond the synced calendar window


@dataclass(frozen=True)
class CalendarSpan:
    """One calendar event, as local dates; `end` is exclusive for all-day events."""

    start: str
    end: str
    all_day: bool


def busy_dates(events: Iterable[CalendarSpan], tz: ZoneInfo) -> set[date]:
    """Local dates that have at least one event on them."""
    busy: set[date] = set()
    for e in events:
        if e.all_day:
            first, last = date.fromisoformat(e.start[:10]), date.fromisoformat(e.end[:10])
            last -= timedelta(days=1)
        else:
            a, b = datetime.fromisoformat(e.start), datetime.fromisoformat(e.end)
            a = a if a.tzinfo else a.replace(tzinfo=tz)
            b = b if b.tzinfo else b.replace(tzinfo=tz)
            first, last = a.astimezone(tz).date(), b.astimezone(tz).date()
            if b > a and b.astimezone(tz).time() == datetime.min.time():
                last -= timedelta(days=1)
        last = max(last, first)
        for n in range((last - first).days + 1):
            busy.add(first + timedelta(days=n))
    return busy


def _off(d: date, holidays: Mapping[date, str]) -> bool:
    return d.weekday() >= 5 or d in holidays


def find_bridge_days(
    start: date,
    end: date,
    holidays: Mapping[date, str],
    busy: set[date],
    checked_until: date | None = None,
) -> list[BridgeDay]:
    """Calendar-free bridge days from start to end, most days off first, then earliest.

    `holidays` must cover a day either side of the range. `checked_until` is the last day the
    calendar knows about (None: none, so every day is unchecked).
    """
    found: list[BridgeDay] = []
    for n in range((end - start).days + 1):
        d = start + timedelta(days=n)
        if day_kind(d, holidays) is not DayKind.BRIDGE or d in busy:
            continue
        first, last = d, d
        while _off(first - timedelta(days=1), holidays):
            first -= timedelta(days=1)
        while _off(last + timedelta(days=1), holidays):
            last += timedelta(days=1)
        checked = checked_until is not None and d <= checked_until
        found.append(BridgeDay(d, (last - first).days + 1, first, last, checked))
    found.sort(key=lambda b: (-b.days_off, b.day))
    return found


def bridge_text(b: BridgeDay) -> str:
    return (
        f"{b.day:%a} {b.day.day} {b.day:%B} is a bridge day: take it off and get {b.days_off} days"
    )


def day_line(found: list[BridgeDay], today: date) -> str | None:
    """The best bridge day within 8 weeks as one sentence; None when there is none."""
    soon = [b for b in found if today <= b.day <= today + timedelta(days=LINE_WITHIN_DAYS)]
    return bridge_text(soon[0]) if soon else None


def review_line(found: list[BridgeDay]) -> str | None:
    """Top bridge days of the next 12 months for the weekly review; None when there is none."""
    top = found[:REVIEW_TOP]
    if not top:
        return None
    parts = [f"{b.day:%a} {b.day.day} {b.day:%b} ({b.days_off} days off)" for b in top]
    return "Bridge days ahead: " + ", ".join(parts)


def horizon(settings: Settings, clock: Clock) -> tuple[date, date]:
    """First and last local day searched: today and the 12 months after."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    return today, today + timedelta(days=HORIZON_DAYS - 1)


def upcoming_bridge_days(
    repo: Repository, settings: Settings, clock: Clock, holidays: Mapping[date, str] | None = None
) -> tuple[date, list[BridgeDay]]:
    """Today and the free bridge days of the next 12 months (cached holidays or Easter rules
    unless `holidays` is given)."""
    tz = ZoneInfo(settings.timezone)
    today, end = horizon(settings, clock)
    if holidays is None:
        holidays = known_holidays(repo.session, today, end)
    snapshot = list_events(repo, settings, clock)
    spans = [CalendarSpan(e.start, e.end, e.all_day) for e in snapshot.events] if snapshot else []
    checked_until = (
        snapshot.as_of.astimezone(tz).date() + timedelta(days=DAYS_AHEAD) if snapshot else None
    )
    found = find_bridge_days(today, end, holidays, busy_dates(spans, tz), checked_until)
    return today, found
