"""Coverage of a source's run log: which local days (and hours, for dense sources) have data.

Pure logic, no I/O. A day is `complete` when at least `COMPLETE_RATIO` of the expected runs
succeeded, `partial` when some did, `missing` when none did, and `unknown` when it lies before
the first logged run (we cannot tell). For a source whose past cannot be fetched again
(`replayable=False`) a `partial` or `missing` day is `permanent` instead: the gap is final.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

State = Literal["complete", "partial", "missing", "unknown", "permanent"]

COMPLETE_RATIO = 0.8


@dataclass(frozen=True)
class Run:
    started_at: datetime  # timezone-aware
    ok: bool
    backfill: bool = False  # written by the gap healer; started_at is the day it filled


@dataclass(frozen=True)
class DayCoverage:
    day: date
    state: State
    ok_runs: int
    expected_runs: int
    hours: list[State] | None = None  # one entry per local hour of the day, dense sources only


def expected_per_day(interval_minutes: int) -> float:
    return 24 * 60 / max(1, interval_minutes)


def _classify(ok: int, expected: float, first_known: bool, replayable: bool) -> State:
    if not first_known:
        return "unknown"
    needed = max(1, math.ceil(expected * COMPLETE_RATIO)) if expected > 0 else 1
    if ok >= needed:
        return "complete"
    if ok == 0 and expected <= 0:
        return "complete"  # nothing was expected yet
    state: State = "partial" if ok > 0 else "missing"
    return state if replayable else "permanent"


def _day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)  # UTC: subtraction is then real elapsed time


def coverage(
    runs: Iterable[Run],
    expected_runs_per_day: float,
    days: int,
    tz: ZoneInfo,
    now: datetime,
    *,
    replayable: bool = True,
    dense: bool = False,
) -> list[DayCoverage]:
    """Per-day coverage for the last `days` local days ending today, oldest first.

    Expected runs scale with the real length of the day (a DST day has 23 or 25 hours), and
    on the first and the current day only count the part of the day that could have run.
    """
    run_list = sorted(runs, key=lambda r: r.started_at)
    first = run_list[0].started_at if run_list else None
    today = now.astimezone(tz).date()
    result: list[DayCoverage] = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        start, end = _day_bounds(day, tz)
        lo = max(start, first) if first is not None else end
        hi = min(end, now)
        covered = max(0.0, (hi - lo).total_seconds())
        known = first is not None and first < end
        expected = expected_runs_per_day * covered / 86400 if known else 0.0
        in_day = [r for r in run_list if r.ok and start <= r.started_at < end]
        healed = any(r.backfill for r in in_day)
        ok = sum(1 for r in in_day if not r.backfill)
        if healed:  # a backfilled day counts as fully collected
            ok = max(ok, math.ceil(expected_runs_per_day * (end - start).total_seconds() / 86400))
        state = _classify(ok, expected, known, replayable)
        hours = _hours(run_list, start, end, first, now, replayable, healed) if dense else None
        result.append(DayCoverage(day, state, ok, round(expected), hours))
    return result


def _hours(
    runs: list[Run],
    start: datetime,
    end: datetime,
    first: datetime | None,
    now: datetime,
    replayable: bool,
    healed: bool = False,
) -> list[State]:
    states: list[State] = []
    hour_start = start
    while hour_start < end:
        hour_end = hour_start + timedelta(hours=1)
        if first is None or first >= hour_end or hour_start >= now:
            states.append("unknown")
        elif healed or any(r.ok and hour_start <= r.started_at < hour_end for r in runs):
            states.append("complete")
        else:
            states.append("missing" if replayable else "permanent")
        hour_start = hour_end
    return states
