"""Pencil-in: place open tasks as tentative blocks in free weekday gaps.

Pure logic, no I/O. The result depends only on the arguments (including `now`) and not on the
order of `tasks`, so the same input always gives the same blocks and a calendar feed built from
them keeps stable times. Free time is computed here from working hours minus busy events, commute
windows, lunch and a buffer; callers pass commute windows, soft days and graveyard counts as plain
data.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DEFAULT_TZ = ZoneInfo("Europe/Copenhagen")
SEALED_LABEL = "Sealed evening"  # the only text a sealed evening's block ever shows
POSTPONE_LIMIT = 3  # postponed this many times in a slot -> do not offer that slot again
_ROUND = 5  # minutes


@dataclass(frozen=True)
class PencilTask:
    id: str
    minutes: int | None  # effective duration; None means unknown and the task is not placed
    due: date | None = None
    priority: int = 1  # higher is more urgent
    done: bool = False
    hidden: bool = False  # gemt


@dataclass(frozen=True)
class PencilBlock:
    task_id: str
    start: datetime
    end: datetime
    hidden: bool = False  # the source (a sealed event) must not be named
    label: str | None = None  # fixed public label; replaces any title when `hidden`


@dataclass(frozen=True)
class PencilSettings:
    workday_start: time = time(9)
    workday_end: time = time(17)
    lunch: tuple[time, time] = (time(12), time(13))
    buffer_min: int = 10
    max_per_day: int = 2
    tz: ZoneInfo = DEFAULT_TZ
    commute: Sequence[tuple[datetime, datetime]] = ()
    soft_days: frozenset[date] = frozenset()
    # (task id, weekday, start hour) -> times the task was postponed out of that slot
    postponed: Mapping[tuple[str, int, int], int] = field(default_factory=dict)


Interval = tuple[datetime, datetime]


def _merge(spans: Iterable[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _gaps(window: Interval, blocked: Sequence[Interval]) -> list[Interval]:
    gaps: list[Interval] = []
    cursor, end = window
    for b_start, b_end in _merge(blocked):
        if b_end <= cursor or b_start >= end:
            continue
        if b_start > cursor:
            gaps.append((cursor, b_start))
        cursor = max(cursor, b_end)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def free_between(window: Interval, blocked: Sequence[Interval]) -> list[Interval]:
    """The parts of `window` not covered by any `blocked` interval."""
    return _gaps(window, blocked)


def _round_up(moment: datetime) -> datetime:
    base = moment.replace(second=0, microsecond=0)
    if base < moment:
        base += timedelta(minutes=1)
    return base + timedelta(minutes=(-base.minute) % _ROUND)


def _candidate_starts(gap: Interval) -> list[datetime]:
    first = _round_up(gap[0])
    out = [first]
    nxt = first.replace(minute=0) + timedelta(hours=1)
    while nxt < gap[1]:
        out.append(nxt)
        nxt += timedelta(hours=1)
    return out


def _sort_key(task: PencilTask, today: date) -> tuple[int, date, int, str]:
    overdue = task.due is not None and task.due < today
    return (0 if overdue else 1, task.due or date.max, -task.priority, task.id)


def free_gaps(
    busy: Iterable[Interval], days: int, settings: PencilSettings, now: datetime
) -> list[Interval]:
    """Free weekday gaps over the next `days` days, sorted by start.

    Same free time `pencil_blocks` uses: working hours from `now` minus busy events and commute
    windows (each plus the buffer) and lunch. Nothing is placed in them.
    """
    tz = settings.tz
    local_now = now.astimezone(tz)
    buf = timedelta(minutes=settings.buffer_min)
    blocked = [(s.astimezone(tz) - buf, e.astimezone(tz) + buf) for s, e in busy]
    blocked += [(s.astimezone(tz) - buf, e.astimezone(tz) + buf) for s, e in settings.commute]
    out: list[Interval] = []
    for offset in range(days):
        day = local_now.date() + timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        window = (
            max(datetime.combine(day, settings.workday_start, tz), local_now),
            datetime.combine(day, settings.workday_end, tz),
        )
        lunch = (
            datetime.combine(day, settings.lunch[0], tz),
            datetime.combine(day, settings.lunch[1], tz),
        )
        out.extend(_gaps(window, [*blocked, lunch]))
    return out


def sealed_block(key: str, start: datetime, end: datetime) -> PencilBlock:
    """A hidden block for a sealed evening: carries the fixed label and nothing about the event."""
    return PencilBlock(f"sealed-{key}", start, end, hidden=True, label=SEALED_LABEL)


def pencil_blocks(
    tasks: Iterable[PencilTask],
    busy: Iterable[Interval],
    days: int,
    settings: PencilSettings,
    now: datetime,
) -> list[PencilBlock]:
    """Place each eligible task in the earliest free weekday gap, at most `max_per_day` a day.

    Eligible: not done, not hidden, positive duration. Order: overdue first, then due date, then
    priority. Gaps exclude busy events (plus buffer), commute windows and lunch; soft days halve
    the per-day cap; a slot postponed `POSTPONE_LIMIT`+ times for a task is skipped for it.
    Returns blocks sorted by start time.
    """
    tz = settings.tz
    local_now = now.astimezone(tz)
    today = local_now.date()
    buf = timedelta(minutes=settings.buffer_min)
    blocked = [(s.astimezone(tz) - buf, e.astimezone(tz) + buf) for s, e in busy]
    blocked += [(s.astimezone(tz) - buf, e.astimezone(tz) + buf) for s, e in settings.commute]
    eligible = sorted(
        (t for t in tasks if not t.done and not t.hidden and t.minutes and t.minutes > 0),
        key=lambda t: _sort_key(t, today),
    )
    per_day: dict[date, int] = {}
    placed: list[PencilBlock] = []
    for task in eligible:
        length = timedelta(minutes=task.minutes or 0)
        block = _place(task, length, days, settings, local_now, blocked, per_day)
        if block is not None:
            placed.append(block)
            blocked.append((block.start - buf, block.end + buf))
            day = block.start.date()
            per_day[day] = per_day.get(day, 0) + 1
    return sorted(placed, key=lambda b: (b.start, b.task_id))


def _place(
    task: PencilTask,
    length: timedelta,
    days: int,
    settings: PencilSettings,
    now: datetime,
    blocked: Sequence[Interval],
    per_day: Mapping[date, int],
) -> PencilBlock | None:
    tz = settings.tz
    for offset in range(days):
        day = now.date() + timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        cap = settings.max_per_day
        if day in settings.soft_days:
            cap = max(1, cap // 2)
        if per_day.get(day, 0) >= cap:
            continue
        window = (
            max(datetime.combine(day, settings.workday_start, tz), now),
            datetime.combine(day, settings.workday_end, tz),
        )
        lunch = (
            datetime.combine(day, settings.lunch[0], tz),
            datetime.combine(day, settings.lunch[1], tz),
        )
        for gap in _gaps(window, [*blocked, lunch]):
            for start in _candidate_starts(gap):
                if start + length > gap[1]:
                    break
                if (
                    settings.postponed.get((task.id, day.weekday(), start.hour), 0)
                    >= POSTPONE_LIMIT
                ):
                    continue
                return PencilBlock(task.id, start, start + length)
    return None
