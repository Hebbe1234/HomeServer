"""Week margin: free minutes per day for the next 7 days, an 8-week baseline and a squeeze rule.

Pure logic apart from `stored_history`. Everything depends only on the arguments (including
`now`). Waking time is 08:00-22:00 every day; timed events, commute windows (weekdays) and tasks
block it. All-day events do not block, timed events without a usable end count as 60 minutes,
overlaps are merged. Parsing and the default task length are shared with the event picker.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from homeserver.event_picker import DEFAULT_TZ, TASK_BLOCK, parse_iso
from homeserver.queries import GRAVEYARD_THRESHOLD
from homeserver.rhythms import OVERDUE_RATIO, titles_match
from homeserver.store.repo import Repository

DAY_START = time(8)
DAY_END = time(22)
DEFAULT_EVENT = timedelta(hours=1)
BASELINE_WEEKS = 8
MIN_HISTORY_WEEKS = 4
SQUEEZE_RATIO = 0.75
MAX_BLOCKERS = 3
MAX_CANDIDATES = 3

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


def _events_in_week(history: Sequence[MarginEvent], start: date, tz: ZoneInfo) -> list[MarginEvent]:
    end = start + timedelta(days=7)
    return [
        ev
        for ev in history
        if start <= parse_iso(ev.start, tz).astimezone(tz).date() < end
        or (ev.end and start < parse_iso(ev.end, tz).astimezone(tz).date() < end)
    ]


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
        week_events = _events_in_week(history, start, tz)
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


@dataclass(frozen=True)
class Candidate:
    kind: str  # "task" (stuck in the Task graveyard) or "event" (a rhythm you keep skipping)
    title: str
    reason: str
    day: date | None = None  # the day the event falls on this week
    score: float = 0.0


def rank_candidates(
    stuck_tasks: Sequence[tuple[str, int]],
    slipping_rhythms: Sequence[tuple[str, float]],
    week_events: Sequence[tuple[str, date]],
    limit: int = MAX_CANDIDATES,
) -> tuple[Candidate, ...]:
    """The cheapest items to drop or move: graveyard tasks (title, postponements) and events this
    week whose recurring rhythm (title, overdue ratio) is being skipped. Each score is relative to
    its own threshold so both kinds compare; the highest scores come first. Empty inputs give an
    empty result."""
    found = [
        Candidate("task", title, f"postponed {n} times", None, n / GRAVEYARD_THRESHOLD)
        for title, n in stuck_tasks
    ]
    for title, day in sorted(week_events, key=lambda e: (e[1], e[0])):
        ratios = [r for name, r in slipping_rhythms if titles_match(title, name)]
        if ratios:
            ratio = max(ratios)
            found.append(
                Candidate(
                    "event",
                    title,
                    f"a rhythm you keep missing ({ratio:.1f}x overdue)",
                    day,
                    ratio / OVERDUE_RATIO,
                )
            )
    found.sort(key=lambda c: (-c.score, c.kind, c.title))
    return tuple(found[:limit])


def stored_history(repo: Repository) -> list[MarginEvent]:
    """Calendar events kept by the gcal history backfill (reads the store)."""
    found = []
    for r in repo.list_records("gcal", "event_history"):
        p = r.payload
        if "start" not in p:
            continue
        found.append(
            MarginEvent(
                str(p.get("summary") or ""),
                str(p["start"]),
                str(p["end"]) if p.get("end") else None,
                bool(p.get("all_day")),
            )
        )
    return found


def review_margin_line(
    week_start: date,
    history: Sequence[MarginEvent],
    commute: Sequence[CommuteWindow] = (),
    tz: ZoneInfo = DEFAULT_TZ,
) -> str | None:
    """'Last week had 21 free hours (a normal week has 24)' from the stored calendar history of a
    finished Monday-Sunday week; None when the week has no stored events. The comparison uses the
    8 weeks before it and is left out without enough history."""
    events = _events_in_week(history, week_start, tz)
    if not events:
        return None
    days = week_free_minutes(week_start, events, (), commute, tz)
    line = f"Last week had {_hours(sum(d.free_minutes for d in days))} free hours"
    usual, _ = baseline(week_start, history, commute, tz)
    return line if usual is None else f"{line} (a normal week has {_hours(usual)})"


def _hours(minutes: int) -> int:
    return round(minutes / 60)
