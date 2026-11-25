"""Weekly review facts: aggregates of one Monday-Sunday week compared with the week before.

The hub only assembles numbers (no LLM, no payees, names or text); Claude writes the narrative.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_completion_history
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

# WMO weather codes (Open-Meteo): drizzle, rain, showers, thunderstorm / snow, snow showers.
RAIN_CODES = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99})
SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})


@dataclass(frozen=True)
class Metric:
    this_week: float | None
    previous_week: float | None
    delta: float | None  # this_week - previous_week; None unless both are known


@dataclass(frozen=True)
class WeeklyReview:
    week_start: date  # Monday
    week_end: date  # Sunday
    sections: dict[str, dict[str, Metric]]  # section -> metric name -> comparison
    sources_missing: list[str]  # sources without data in the week, or not fetched to its end


def last_full_week_start(today: date) -> date:
    """The Monday of the most recent complete Monday-Sunday week before `today`."""
    return today - timedelta(days=today.weekday() + 7)


def _bounds(start: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[Monday 00:00, next Monday 00:00) in local time as UTC; DST-safe (wall-clock midnights)."""
    first = datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC)
    last = datetime.combine(start + timedelta(days=7), time.min, tzinfo=tz).astimezone(UTC)
    return first, last


def _metric(this: float | None, previous: float | None) -> Metric:
    delta = round(this - previous, 2) if this is not None and previous is not None else None
    return Metric(this, previous, delta)


def _num(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _activities(records: list[Record]) -> dict[str, float]:
    return {
        "count": float(len(records)),
        "distance_km": round(
            sum(_num(r.payload.get("distance_m")) or 0 for r in records) / 1000, 1
        ),
        "duration_h": round(sum(_num(r.payload.get("duration_s")) or 0 for r in records) / 3600, 1),
    }


def _sleep(records: list[Record], days: set[str]) -> dict[str, float | None]:
    hours = [
        secs / 3600
        for r in records
        if r.external_id in days and (secs := _num(r.payload.get("sleep_seconds"))) is not None
    ]
    return {
        "average_hours": round(sum(hours) / len(hours), 1) if hours else None,
        "nights_recorded": float(len(hours)),
    }


def _weather(records: list[Record], tz: ZoneInfo) -> dict[str, float | None]:
    """Temperature range and days with rain or snow; all None without observations."""
    if not records:
        return {
            "temperature_min_c": None,
            "temperature_max_c": None,
            "rainy_days": None,
            "snowy_days": None,
        }
    temps = [t for r in records if (t := _num(r.payload.get("temperature_c"))) is not None]
    rainy: set[date] = set()
    snowy: set[date] = set()
    for r in records:
        code = r.payload.get("weather_code")
        day = r.observed_at.astimezone(tz).date()
        if code in RAIN_CODES:
            rainy.add(day)
        elif code in SNOW_CODES:
            snowy.add(day)
    return {
        "temperature_min_c": round(min(temps), 1) if temps else None,
        "temperature_max_c": round(max(temps), 1) if temps else None,
        "rainy_days": float(len(rainy)),
        "snowy_days": float(len(snowy)),
    }


def _stale(repo: Repository, source: str, week_end_utc: datetime) -> bool:
    """True when the source was not successfully fetched up to the end of the week."""
    status = repo.get_status(source)
    return status is None or status.last_success is None or status.last_success < week_end_utc


def _compare(
    this: Mapping[str, float | None], previous: Mapping[str, float | None]
) -> dict[str, Metric]:
    return {name: _metric(value, previous.get(name)) for name, value in this.items()}


def get_weekly_review(
    repo: Repository, settings: Settings, clock: Clock, week_start: date | None = None
) -> WeeklyReview:
    """Facts of one local Monday-Sunday week and its change against the week before.

    Defaults to the last full week. `week_start` must be a Monday that is not in the future.
    Sources with no data in the week (or not fetched to its end) are listed in `sources_missing`
    and their section is left out.
    """
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    if week_start is None:
        week_start = last_full_week_start(today)
    if week_start.weekday() != 0:
        raise ValueError("week_start must be a Monday")
    if week_start > today:
        raise ValueError("week_start must not be in the future")
    prev_start = week_start - timedelta(days=7)
    start, end = _bounds(week_start, tz)
    prev_start_utc, prev_end = _bounds(prev_start, tz)

    def between(source: str, kind: str, a: datetime, b: datetime) -> list[Record]:
        return repo.list_records_between(source, kind, a, b)

    sections: dict[str, dict[str, Metric]] = {}
    missing: list[str] = []

    def week_days(first: date) -> set[str]:
        return {(first + timedelta(days=n)).isoformat() for n in range(7)}

    # Garmin: activities and sleep.
    acts = between("garmin", "activity", start, end)
    acts_prev = between("garmin", "activity", prev_start_utc, prev_end)
    sleep = repo.list_records("garmin", "daily_summary")
    sleep_this = _sleep(sleep, week_days(week_start))
    garmin_stale = _stale(repo, "garmin", end)
    if acts:
        sections["activities"] = _compare(_activities(acts), _activities(acts_prev))
    if sleep_this["nights_recorded"]:
        sections["sleep"] = _compare(sleep_this, _sleep(sleep, week_days(prev_start)))
    if garmin_stale or not (acts or sleep_this["nights_recorded"]):
        missing.append("garmin")

    # Todoist: completions (recorded events and snapshot differences).
    todoist_has = any(
        between("todoist", kind, start, end) for kind in ("task_completed", "task_snapshot")
    )
    if todoist_has:
        history = get_completion_history(repo, settings, clock, (today - prev_start).days + 1)
        counts = {h.day: h.count for h in history}

        def total(first: date) -> float:
            return float(sum(counts.get(first + timedelta(days=n), 0) for n in range(7)))

        sections["tasks"] = {"completed": _metric(total(week_start), total(prev_start))}
    if not todoist_has or _stale(repo, "todoist", end):
        missing.append("todoist")

    # Weather: observations of the week.
    obs = between("weather", "current", start, end)
    if obs:
        sections["weather"] = _compare(
            _weather(obs, tz), _weather(between("weather", "current", prev_start_utc, prev_end), tz)
        )
    if not obs or _stale(repo, "weather", end):
        missing.append("weather")

    return WeeklyReview(week_start, week_start + timedelta(days=6), sections, missing)
