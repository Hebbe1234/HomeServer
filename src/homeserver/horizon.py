"""Horizon: the next "nice" things to look forward to, and whether there are any soon.

Pure logic, no I/O. A nice item is a calendar event whose title contains one of the configured
keywords, a person's birthday, or a pick the caller passes in (e.g. an accepted quest). The
horizon is empty when nothing nice falls within `horizon_empty_days` days (today is day 0, the
threshold day itself still counts).
"""

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from homeserver.core.config import Settings

MAX_ITEMS = 5


class _CalendarEvent(Protocol):
    @property
    def summary(self) -> str: ...
    @property
    def start(self) -> str: ...  # ISO datetime, or ISO date for all-day events
    @property
    def all_day(self) -> bool: ...


class _Person(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def birth_month(self) -> int: ...
    @property
    def birth_day(self) -> int: ...


@dataclass(frozen=True)
class HorizonPick:
    title: str
    date: date


@dataclass(frozen=True)
class HorizonItem:
    title: str
    date: date
    days_until: int
    source: str  # "calendar", "birthday" or "pick"


@dataclass(frozen=True)
class Horizon:
    next: HorizonItem | None
    items: list[HorizonItem]  # the next few, soonest first
    empty: bool
    empty_days: int


def _event_date(event: _CalendarEvent, tz: ZoneInfo) -> date:
    if event.all_day:
        return date.fromisoformat(event.start[:10])
    moment = datetime.fromisoformat(event.start)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=tz)
    return moment.astimezone(tz).date()


def _birthday(month: int, day: int, year: int) -> date:
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def _is_nice(summary: str, keywords: list[str]) -> bool:
    title = summary.casefold()
    return any(k in title for k in keywords)


def nice_days(
    events: Iterable[_CalendarEvent],
    people: Iterable[_Person],
    settings: Settings,
    first: date,
    last: date,
) -> set[date]:
    """The days in [first, last] with a keyword calendar event or a birthday (same classifier
    as `build_horizon`, but also for past days)."""
    tz = ZoneInfo(settings.timezone)
    keywords = [k.casefold() for k in settings.horizon_keyword_list]
    days = {
        d
        for e in events
        if _is_nice(e.summary, keywords) and first <= (d := _event_date(e, tz)) <= last
    }
    for person in people:
        for year in range(first.year, last.year + 1):
            if first <= (d := _birthday(person.birth_month, person.birth_day, year)) <= last:
                days.add(d)
    return days


def longest_empty_stretch(first: date, last: date, nice: set[date]) -> int:
    """The most consecutive days in [first, last] without a nice day."""
    best = run = 0
    for n in range((last - first).days + 1):
        run = 0 if first + timedelta(days=n) in nice else run + 1
        best = max(best, run)
    return best


def build_horizon(
    events: Iterable[_CalendarEvent],
    people: Iterable[_Person],
    whats_on_picks: Iterable[HorizonPick],
    settings: Settings,
    today: date,
) -> Horizon:
    tz = ZoneInfo(settings.timezone)
    keywords = [k.casefold() for k in settings.horizon_keyword_list]
    found: list[HorizonItem] = []

    def add(title: str, day: date, source: str) -> None:
        if day >= today:  # earlier days are stale calendar data
            found.append(HorizonItem(title, day, (day - today).days, source))

    for event in events:
        if _is_nice(event.summary, keywords):
            add(event.summary, _event_date(event, tz), "calendar")
    for person in people:
        when = _birthday(person.birth_month, person.birth_day, today.year)
        if when < today:
            when = _birthday(person.birth_month, person.birth_day, today.year + 1)
        add(f"{person.name}'s birthday", when, "birthday")
    for pick in whats_on_picks:
        add(pick.title, pick.date, "pick")

    found.sort(key=lambda i: (i.days_until, i.title))
    limit = settings.horizon_empty_days
    return Horizon(
        next=found[0] if found else None,
        items=found[:MAX_ITEMS],
        empty=not any(i.days_until <= limit for i in found),
        empty_days=limit,
    )
