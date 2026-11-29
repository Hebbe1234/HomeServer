"""Away intervals (trips, holidays) inferred from the calendar and from Wi-Fi presence.

Calendar rule: an event whose title contains one of the keywords and which spans at least
`min_days` calendar days (all-day events: Google's end date is exclusive). Presence rule: an
absence block of at least `presence_hours`. Overlapping or touching windows merge.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

DEFAULT_TZ = ZoneInfo("Europe/Copenhagen")


class CalendarEvent(Protocol):
    @property
    def summary(self) -> str: ...
    @property
    def start(self) -> str: ...  # ISO datetime, or ISO date for all-day events
    @property
    def end(self) -> str: ...
    @property
    def all_day(self) -> bool: ...


@dataclass(frozen=True)
class AwayWindow:
    start: datetime
    end: datetime
    source: str  # "calendar", "presence" or "calendar+presence" after a merge
    title: str | None = None


def _local_midnight(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)


def _instant(text: str, tz: ZoneInfo) -> datetime:
    moment = datetime.fromisoformat(text)
    return (moment if moment.tzinfo else moment.replace(tzinfo=tz)).astimezone(UTC)


def _calendar_window(
    event: CalendarEvent, keywords: Sequence[str], min_days: int, tz: ZoneInfo
) -> AwayWindow | None:
    title = event.summary.casefold()
    if not any(k.strip() and k.strip().casefold() in title for k in keywords):
        return None
    if event.all_day:
        first, last = date.fromisoformat(event.start[:10]), date.fromisoformat(event.end[:10])
        if (last - first).days < min_days:
            return None
        return AwayWindow(
            _local_midnight(first, tz), _local_midnight(last, tz), "calendar", event.summary
        )
    start, end = _instant(event.start, tz), _instant(event.end, tz)
    first_day = start.astimezone(tz).date()
    last_day = (end - timedelta(microseconds=1)).astimezone(tz).date()
    if end <= start or (last_day - first_day).days + 1 < min_days:
        return None
    return AwayWindow(start, end, "calendar", event.summary)


def _merge(windows: list[AwayWindow]) -> list[AwayWindow]:
    merged: list[AwayWindow] = []
    for w in sorted(windows, key=lambda w: (w.start, w.end)):
        if merged and w.start <= merged[-1].end:
            last = merged[-1]
            sources = sorted(set(last.source.split("+")) | set(w.source.split("+")))
            merged[-1] = AwayWindow(
                last.start,
                max(last.end, w.end),
                "+".join(sources),
                last.title or w.title,
            )
        else:
            merged.append(w)
    return merged


def detect_away(
    events: Sequence[CalendarEvent],
    presence_blocks: Sequence[tuple[datetime, datetime]],
    now: datetime,
    keywords: Sequence[str],
    min_days: int = 2,
    presence_hours: float = 36,
    tz: ZoneInfo = DEFAULT_TZ,
) -> list[AwayWindow]:
    """Away windows in chronological order; presence windows never extend past `now`."""
    windows = [w for e in events if (w := _calendar_window(e, keywords, min_days, tz)) is not None]
    threshold = timedelta(hours=presence_hours)
    windows += [
        AwayWindow(s.astimezone(UTC), min(e, now).astimezone(UTC), "presence")
        for s, e in presence_blocks
        if e - s >= threshold
    ]
    return _merge(windows)
