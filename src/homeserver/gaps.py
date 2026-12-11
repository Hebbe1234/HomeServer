"""Coverage of a source's run log: which local days (and hours, for dense sources) have data.

Pure logic, no I/O. A day is `complete` when at least `COMPLETE_RATIO` of the expected runs
succeeded, `partial` when some did, `missing` when none did, and `unknown` when it lies before
the first logged run (we cannot tell). For a source whose past cannot be fetched again
(`replayable=False`) a `partial` or `missing` day is `permanent` instead: the gap is final.
"""

import math
from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from homeserver.core.clock import Clock
    from homeserver.core.config import Settings
    from homeserver.store.repo import Repository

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
    # Only successful runs count; sorted by time, so a day's runs are a bisected slice.
    ok_runs = [r for r in run_list if r.ok]
    ok_times = [r.started_at for r in ok_runs]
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
        in_day = ok_runs[bisect_left(ok_times, start) : bisect_left(ok_times, end)]
        healed = any(r.backfill for r in in_day)
        ok = sum(1 for r in in_day if not r.backfill)
        if healed:  # a backfilled day counts as fully collected
            ok = max(ok, math.ceil(expected_runs_per_day * (end - start).total_seconds() / 86400))
        state = _classify(ok, expected, known, replayable)
        hours = _hours(ok_times, start, end, first, now, replayable, healed) if dense else None
        result.append(DayCoverage(day, state, ok, round(expected), hours))
    return result


def _hours(
    ok_times: list[datetime],  # start times of the successful runs, sorted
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
        elif healed or bisect_left(ok_times, hour_start) < bisect_left(ok_times, hour_end):
            states.append("complete")
        else:
            states.append("missing" if replayable else "permanent")
        hour_start = hour_end
    return states


# Days in these states have no (or too little) data for the source and are left out of analysis.
INCOMPLETE_STATES = frozenset({"missing", "partial", "permanent"})
_MAX_LOOKBACK_DAYS = 400  # the run log is pruned beyond this


def incomplete_days(
    repo: "Repository",
    settings: "Settings",
    clock: "Clock",
    source: str,
    start: date,
    end: date,
) -> set[date]:
    """Local days in [start, end] on which `source` was missing or partly collected.

    Days before the first logged run (unknown) and sources without a configured interval are not
    incomplete: nothing is known, so nothing is left out.
    """
    minutes = getattr(settings, f"{source}_interval_minutes", None)
    if not isinstance(minutes, int):
        return set()
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    days = min((today - start).days + 1, _MAX_LOOKBACK_DAYS)
    if days < 1:
        return set()
    since = datetime.combine(today - timedelta(days=days), time.min, tzinfo=tz)
    runs = [Run(r.started_at, r.ok) for r in repo.list_runs(source, since)]
    cov = coverage(runs, expected_per_day(minutes), days, tz, now)
    return {c.day for c in cov if c.state in INCOMPLETE_STATES and start <= c.day <= end}


def incomplete_note(source: str, count: int) -> str | None:
    """ "N days of <source> data are incomplete and left out"; None when nothing was left out."""
    if count < 1:
        return None
    noun = "day" if count == 1 else "days"
    verb = "is" if count == 1 else "are"
    return f"{count} {noun} of {source} data {verb} incomplete and left out"
