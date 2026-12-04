"""Fjord pulse read side: the storm-surge rule, the month's extremes and the Day line.

The `fjord` source stores DMI tide-gauge observations. The water level of the main gauge (Alborg
Ost) is "unusual" when the latest value is at or above the 98th percentile of its own history
(once at least 30 days exist), else at or above a fixed limit in cm. A latest value older than the
source's value age is stale: no status, no line.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

STATION = "20302"  # Alborg Ost I
LEVEL = "sea_reg"
TEMPERATURE = "tw"
PERCENTILE = 98.0
MIN_HISTORY_DAYS = 30
HISTORY_DAYS = 365

Status = Literal["ok", "stale", "unknown"]
Basis = Literal["percentile", "limit"]

Observation = tuple[datetime, float]  # observed_at, value


@dataclass(frozen=True)
class Surge:
    unusual: bool
    basis: Basis
    threshold: float  # cm


@dataclass(frozen=True)
class MonthStats:
    month: str  # YYYY-MM
    high_cm: float | None
    low_cm: float | None
    mean_water_temperature_c: float | None


@dataclass(frozen=True)
class FjordResult:
    status: Status
    observed_at: datetime | None
    level_cm: float | None
    unusual: bool
    basis: Basis | None
    threshold_cm: float | None
    water_temperature_c: float | None
    month: MonthStats | None
    line: str | None  # the Day-screen line; None unless the level is unusual and fresh


def percentile(values: list[float], pct: float) -> float:
    """Linear-interpolated percentile (the same convention as numpy's default)."""
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct / 100
    lower = int(rank)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)


def surge_rule(latest: Observation, history: list[Observation], limit_cm: float) -> Surge:
    """Unusual at or above p98 of `history` when it spans 30 days, else at or above `limit_cm`.

    `history` is every earlier observation; the latest value is not part of its own baseline.
    """
    at, value = latest
    earlier = [(t, v) for t, v in history if t < at]
    if earlier and at - min(t for t, _ in earlier) >= timedelta(days=MIN_HISTORY_DAYS):
        threshold = percentile([v for _, v in earlier], PERCENTILE)
        return Surge(value >= threshold, "percentile", threshold)
    return Surge(value >= limit_cm, "limit", limit_cm)


def month_stats(
    levels: list[Observation], temperatures: list[Observation], year: int, month: int, tz: ZoneInfo
) -> MonthStats | None:
    """Highest and lowest level and mean water temperature of one local calendar month."""

    def inside(rows: list[Observation]) -> list[float]:
        return [
            v for t, v in rows if t.astimezone(tz).year == year and t.astimezone(tz).month == month
        ]

    lv, tw = inside(levels), inside(temperatures)
    if not lv and not tw:
        return None
    return MonthStats(
        f"{year:04d}-{month:02d}",
        max(lv) if lv else None,
        min(lv) if lv else None,
        round(sum(tw) / len(tw), 1) if tw else None,
    )


def _station_temperature(repo: Repository, since: datetime) -> list[Observation]:
    """Water temperature from any configured station (the level gauge has none)."""
    return [
        (r.observed_at, float(r.payload["value"]))
        for r in repo.list_records("fjord", "observation", since=since)
        if r.payload.get("parameter") == TEMPERATURE
    ]


def _all_levels(repo: Repository, since: datetime) -> list[Observation]:
    return [
        (r.observed_at, float(r.payload["value"]))
        for r in repo.list_records("fjord", "observation", since=since)
        if r.payload.get("station") == STATION and r.payload.get("parameter") == LEVEL
    ]


def _previous_month(day: date) -> tuple[int, int]:
    first = day.replace(day=1)
    last = first - timedelta(days=1)
    return last.year, last.month


def review_month_line(
    repo: Repository, settings: Settings, week_start: date, today: date
) -> str | None:
    """The monthly review line, only for the first review of a month.

    A review whose Sunday falls on day 1-7 is the first one of that month; it reports the month
    that just ended. None when the month has no stored observation.
    """
    week_end = week_start + timedelta(days=6)
    if week_end.day > 7 or week_end > today:
        return None
    tz = ZoneInfo(settings.timezone)
    year, month = _previous_month(week_end)
    since = datetime.combine(date(year, month, 1), time.min, tzinfo=tz).astimezone(UTC)
    stats = month_stats(
        _all_levels(repo, since), _station_temperature(repo, since), year, month, tz
    )
    if stats is None:
        return None
    parts = []
    if stats.high_cm is not None and stats.low_cm is not None:
        parts.append(f"highest {stats.high_cm:+.0f} cm, lowest {stats.low_cm:+.0f} cm")
    if stats.mean_water_temperature_c is not None:
        parts.append(f"water {stats.mean_water_temperature_c:.1f} C on average")
    return f"Fjord in {date(year, month, 1):%B}: " + ", ".join(parts)


def get_fjord(repo: Repository, settings: Settings, clock: Clock) -> FjordResult:
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    since = now - timedelta(days=HISTORY_DAYS)
    levels = _all_levels(repo, since)
    if not levels:
        return FjordResult("unknown", None, None, False, None, None, None, None, None)
    latest = levels[-1]
    local = now.astimezone(tz)
    month_since = datetime(local.year, local.month, 1, tzinfo=tz).astimezone(UTC)
    temps = _station_temperature(repo, month_since)
    stats = month_stats(levels, temps, local.year, local.month, tz)
    max_age = timedelta(minutes=settings.fjord_value_max_age_minutes)
    if now - latest[0] > max_age:
        return FjordResult("stale", latest[0], latest[1], False, None, None, None, stats, None)
    surge = surge_rule(latest, levels[:-1], settings.fjord_surge_limit_cm)
    fresh_temps = [(t, v) for t, v in temps if now - t <= max_age]
    temperature = fresh_temps[-1][1] if fresh_temps else None
    line = None
    if surge.unusual:
        line = f"High water in the fjord: {latest[1]:+.0f} cm at Alborg Ost"
    return FjordResult(
        "ok",
        latest[0],
        latest[1],
        surge.unusual,
        surge.basis,
        round(surge.threshold, 1),
        temperature,
        stats,
        line,
    )
