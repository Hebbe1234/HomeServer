"""Goal progress and pace, computed from the sources.

A metric is one line in METRICS: a function `(repo, settings, clock, start, end) -> float`, a
check for whether its source has any data yet, and a unit label. Strava, Garmin, StoryGraph or
YNAB metrics are added the same way.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

Status = Literal["done", "ahead", "on_pace", "behind"]

AHEAD_FACTOR = 1.05
ON_PACE_FACTOR = 0.9


@dataclass(frozen=True)
class Pace:
    fraction: float  # progress / target
    expected_fraction: float  # share of the period elapsed, 0..1
    projected_total: float  # progress extrapolated linearly to the period end
    days_left: int
    status: Status


def pace(target: float, progress: float, start: date, end: date, today: date) -> Pace:
    """Where `progress` stands against a linear plan from `start` to `end` (inclusive)."""
    total_days = (end - start).days + 1
    elapsed_days = min(max((today - start).days, 0), total_days)
    expected_fraction = elapsed_days / total_days
    expected = target * expected_fraction
    if progress >= target:
        status: Status = "done"
    elif expected == 0:
        status = "ahead" if progress > 0 else "on_pace"
    elif progress >= expected * AHEAD_FACTOR:
        status = "ahead"
    elif progress >= expected * ON_PACE_FACTOR:
        status = "on_pace"
    else:
        status = "behind"
    return Pace(
        fraction=progress / target if target else 0.0,
        expected_fraction=expected_fraction,
        projected_total=progress * total_days / elapsed_days if elapsed_days else progress,
        days_left=max((end - today).days, 0),
        status=status,
    )


MetricFn = Callable[[Repository, Settings, Clock, date, date], float]
HasDataFn = Callable[[Repository], bool]


@dataclass(frozen=True)
class Metric:
    compute: MetricFn
    has_data: HasDataFn
    unit: str | None  # label used when the goal has no unit of its own


def _bounds(settings: Settings, start: date, end: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(settings.timezone)
    return (
        datetime.combine(start, time.min, tzinfo=tz),
        datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz),
    )


def _films_watched(
    repo: Repository, settings: Settings, clock: Clock, start: date, end: date
) -> float:
    lo, hi = _bounds(settings, start, end)
    return float(len(repo.list_records_between("letterboxd", "film_watch", lo, hi)))


def _library_loans(
    repo: Repository, settings: Settings, clock: Clock, start: date, end: date
) -> float:
    lo, hi = _bounds(settings, start, end)
    seen: set[str] = set()
    for r in repo.list_records_between("library", "library_snapshot", lo, hi):
        seen.update(str(x["id"]) for x in r.payload.get("loans", []))
    return float(len(seen))


# `manual` goals are not here: their progress is the sum of the goal's own entries.
METRICS: dict[str, Metric] = {
    "films_watched": Metric(
        _films_watched, lambda r: r.latest_record("letterboxd", "film_watch") is not None, "films"
    ),
    "library_loans": Metric(
        _library_loans,
        lambda r: r.latest_record("library", "library_snapshot") is not None,
        "books borrowed",
    ),
}
