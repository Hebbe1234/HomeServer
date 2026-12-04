"""Week margin: free minutes per day for the next 7 days, an 8-week baseline and a squeeze rule.

Pure logic, no I/O. Everything depends only on the arguments (including `now`). Waking time is
08:00-22:00 every day; timed events, commute windows (weekdays) and tasks block it. All-day
events do not block, timed events without a usable end count as 60 minutes, overlaps are merged.
Parsing and the default task length are shared with the quest picker.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from homeserver.quest import DEFAULT_TZ, TASK_BLOCK, parse_iso

DAY_START = time(8)
DAY_END = time(22)
DEFAULT_EVENT = timedelta(hours=1)
BASELINE_WEEKS = 8
MIN_HISTORY_WEEKS = 4
SQUEEZE_RATIO = 0.75
MAX_BLOCKERS = 3

Interval = tuple[datetime, datetime]
CommuteWindow = tuple[time, time, str]


@dataclass(frozen=True)
class MarginEvent:
    title: str
    start: str  # ISO datetime, or ISO date for all-day events
    end: str | None = None
    all_day: bool = False


@dataclass(frozen=True)
class MarginTask:
    title: str
    due: str | None  # ISO date or datetime
    minutes: int | None = None


@dataclass(frozen=True)
class DayMargin:
    day: date
    free_minutes: int
    busy_minutes: int


@dataclass(frozen=True)
class Blocker:
    title: str
    minutes: int
    day: date


@dataclass(frozen=True)
class WeekMargin:
    days: tuple[DayMargin, ...]
    total_minutes: int
    baseline_minutes: int | None  # None when fewer than MIN_HISTORY_WEEKS weeks of history
    history_weeks: int
    squeezed: bool | None  # None means no verdict
    blockers: tuple[Blocker, ...]
    overloaded_day: date | None


def _merge(spans: Iterable[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _event_span(ev: MarginEvent, tz: ZoneInfo) -> Interval | None:
    if ev.all_day:
        return None
    start = parse_iso(ev.start, tz)
    end = parse_iso(ev.end, tz) if ev.end else start + DEFAULT_EVENT
    if end <= start:
        end = start + DEFAULT_EVENT
    return start, end


def _commute_spans(day: date, windows: Sequence[CommuteWindow], tz: ZoneInfo) -> list[Interval]:
    if day.weekday() >= 5:
        return []
    return [(datetime.combine(day, s, tz), datetime.combine(day, e, tz)) for s, e, _ in windows]


def _task_load(
    day: date, tasks: Iterable[MarginTask], tz: ZoneInfo
) -> tuple[list[tuple[str, Interval]], list[tuple[str, int]]]:
    """Timed tasks as spans; date-only tasks with a duration as loose minutes for that day."""
    spans: list[tuple[str, Interval]] = []
    loose: list[tuple[str, int]] = []
    for task in tasks:
        if not task.due:
            continue
        if "T" in task.due:
            start = parse_iso(task.due, tz)
            if start.date() != day:
                continue
            length = timedelta(minutes=task.minutes) if task.minutes else TASK_BLOCK
            spans.append((task.title, (start, start + length)))
        elif task.minutes and date.fromisoformat(task.due[:10]) == day:
            loose.append((task.title, task.minutes))
    return spans, loose


def _clip(span: Interval, lo: datetime, hi: datetime) -> Interval | None:
    start, end = max(span[0], lo), min(span[1], hi)
    return (start, end) if end > start else None


def day_margin(
    day: date,
    events: Sequence[MarginEvent],
    tasks: Sequence[MarginTask] = (),
    commute: Sequence[CommuteWindow] = (),
    tz: ZoneInfo = DEFAULT_TZ,
) -> DayMargin:
    """Free minutes between 08:00 and 22:00 once events, commute and tasks are subtracted."""
    lo, hi = datetime.combine(day, DAY_START, tz), datetime.combine(day, DAY_END, tz)
    spans = [s for ev in events if (s := _event_span(ev, tz))]
    spans += _commute_spans(day, commute, tz)
    task_spans, loose = _task_load(day, tasks, tz)
    spans += [span for _, span in task_spans]
    clipped = [c for s in spans if (c := _clip(s, lo, hi))]
    busy = sum(int((e - s).total_seconds() // 60) for s, e in _merge(clipped))
    total = int((hi - lo).total_seconds() // 60)
    busy = min(total, busy + sum(m for _, m in loose))
    return DayMargin(day, total - busy, busy)


def _week_days(start: date, days: int = 7) -> list[date]:
    return [start + timedelta(days=i) for i in range(days)]


def week_free_minutes(
    start: date,
    events: Sequence[MarginEvent],
    tasks: Sequence[MarginTask] = (),
    commute: Sequence[CommuteWindow] = (),
    tz: ZoneInfo = DEFAULT_TZ,
) -> list[DayMargin]:
    return [day_margin(d, events, tasks, commute, tz) for d in _week_days(start)]


def baseline(
    today: date,
    history: Sequence[MarginEvent],
    commute: Sequence[CommuteWindow] = (),
    tz: ZoneInfo = DEFAULT_TZ,
) -> tuple[int | None, int]:
    """Median free minutes of the trailing 8 weeks (7-day blocks ending yesterday).

    Only weeks with at least one stored event count as history. Returns (median or None, weeks).
    """
    totals: list[int] = []
    for n in range(1, BASELINE_WEEKS + 1):
        start = today - timedelta(days=7 * n)
        end = start + timedelta(days=7)
        week_events = [
            ev
            for ev in history
            if start <= parse_iso(ev.start, tz).astimezone(tz).date() < end
            or (ev.end and start < parse_iso(ev.end, tz).astimezone(tz).date() < end)
        ]
        if not week_events:
            continue
        days = week_free_minutes(start, week_events, (), commute, tz)
        totals.append(sum(d.free_minutes for d in days))
    if len(totals) < MIN_HISTORY_WEEKS:
        return None, len(totals)
    return int(median(totals)), len(totals)


def _blockers(
    days: Sequence[date],
    events: Sequence[MarginEvent],
    tasks: Sequence[MarginTask],
    tz: ZoneInfo,
) -> tuple[Blocker, ...]:
    items: list[Blocker] = []
    for day in days:
        lo, hi = datetime.combine(day, DAY_START, tz), datetime.combine(day, DAY_END, tz)
        for ev in events:
            span = _event_span(ev, tz)
            clipped = _clip(span, lo, hi) if span else None
            if clipped:
                items.append(
                    Blocker(ev.title, int((clipped[1] - clipped[0]).total_seconds() // 60), day)
                )
        task_spans, loose = _task_load(day, tasks, tz)
        items += [Blocker(t, m, day) for t, m in loose]
        for title, span in task_spans:
            clipped = _clip(span, lo, hi)
            if clipped:
                items.append(
                    Blocker(title, int((clipped[1] - clipped[0]).total_seconds() // 60), day)
                )
    items.sort(key=lambda b: (-b.minutes, b.day, b.title))
    return tuple(items[:MAX_BLOCKERS])


def compute_week_margin(
    events: Sequence[MarginEvent],
    tasks: Sequence[MarginTask],
    history: Sequence[MarginEvent],
    now: datetime,
    commute: Sequence[CommuteWindow] = (),
    tz: ZoneInfo = DEFAULT_TZ,
) -> WeekMargin:
    """Free minutes for the 7 days from today, compared with the trailing 8-week median.

    Squeezed when the week total is below 75% of the baseline; with fewer than 4 weeks of
    history there is no verdict (`squeezed` is None).
    """
    today = now.astimezone(tz).date()
    days = tuple(week_free_minutes(today, events, tasks, commute, tz))
    total = sum(d.free_minutes for d in days)
    base, weeks = baseline(today, history, commute, tz)
    squeezed = None if base is None else total < SQUEEZE_RATIO * base
    overloaded = min(days, key=lambda d: (d.free_minutes, d.day)).day
    return WeekMargin(
        days=days,
        total_minutes=total,
        baseline_minutes=base,
        history_weeks=weeks,
        squeezed=squeezed,
        blockers=_blockers(_week_days(today), events, tasks, tz),
        overloaded_day=overloaded,
    )
