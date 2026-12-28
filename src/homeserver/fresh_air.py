"""Fresh-air debt: after two or more days indoors, suggest a dry, mild, free slot in the next 48 h.

The rule is a pure function over the indoor streak, the hourly forecast and the calendar events;
`get_fresh_air` loads those from the store. No MACs or device names leave this module.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.presence import get_indoor_streak
from homeserver.queries import EventResult, list_events
from homeserver.store.repo import Repository

MIN_STREAK_DAYS = 2
HORIZON = timedelta(hours=48)
MIN_SLOT_HOURS = 2
MAX_SLOT_HOURS = 3
DAY_FIRST_HOUR = 9  # the slot lies in daylight: local hours 09:00-16:00 (a Danish November)
DAY_LAST_HOUR = 16
MAX_PRECIP_MM = 0.1
MIN_TEMP_C = 3.0
MAX_WIND_KMH = 30.0
MAX_FORECAST_AGE = timedelta(hours=36)
FORECAST_MODEL = "best_match"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@dataclass(frozen=True)
class ForecastHour:
    start: datetime  # aware UTC, the hour it covers starts here
    temp_c: float
    precip_mm: float
    wind_kmh: float


@dataclass(frozen=True)
class FreshAirSlot:
    starts_at: datetime  # aware UTC
    ends_at: datetime


@dataclass(frozen=True)
class FreshAirSuggestion:
    streak_days: int
    slot: FreshAirSlot
    text: str


@dataclass(frozen=True)
class FreshAirResult:
    streak_days: int | None  # None when presence is unknown
    suggestion: FreshAirSuggestion | None


def _is_good(h: ForecastHour) -> bool:
    return h.precip_mm <= MAX_PRECIP_MM and h.temp_c >= MIN_TEMP_C and h.wind_kmh <= MAX_WIND_KMH


def _busy(events: Sequence[EventResult], tz: ZoneInfo) -> list[tuple[datetime, datetime]]:
    """Timed events as UTC intervals; all-day events do not block an hour outside."""
    busy: list[tuple[datetime, datetime]] = []
    for e in events:
        if e.all_day:
            continue
        a = datetime.fromisoformat(e.start)
        b = datetime.fromisoformat(e.end)
        a = a.replace(tzinfo=tz) if a.tzinfo is None else a
        b = b.replace(tzinfo=tz) if b.tzinfo is None else b
        busy.append((a.astimezone(UTC), b.astimezone(UTC)))
    return busy


def _day_word(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today + timedelta(days=1):
        return "Tomorrow"
    return WEEKDAYS[day.weekday()]


def suggest_slot(
    streak_days: int | None,
    hours: Sequence[ForecastHour],
    events: Sequence[EventResult],
    now: datetime,
    tz: ZoneInfo,
) -> FreshAirSuggestion | None:
    """The first dry, mild, calendar-free daylight stretch (2-3 h) in the next 48 h, if any."""
    if streak_days is None or streak_days < MIN_STREAK_DAYS:
        return None
    busy = _busy(events, tz)
    now_utc = now.astimezone(UTC)
    eligible: list[ForecastHour] = []
    for h in sorted(hours, key=lambda h: h.start):
        local = h.start.astimezone(tz)
        end = h.start + timedelta(hours=1)
        ok = (
            h.start >= now_utc
            and end <= now_utc + HORIZON
            and DAY_FIRST_HOUR <= local.hour < DAY_LAST_HOUR
            and _is_good(h)
            and not any(a < end and h.start < b for a, b in busy)
        )
        if ok:
            eligible.append(h)
            continue
        slot = _first_run(eligible)
        if slot:
            return _suggestion(streak_days, slot, now, tz)
        eligible = []
    slot = _first_run(eligible)
    return _suggestion(streak_days, slot, now, tz) if slot else None


def _first_run(run: list[ForecastHour]) -> list[ForecastHour] | None:
    return run[:MAX_SLOT_HOURS] if len(run) >= MIN_SLOT_HOURS else None


def _suggestion(
    streak_days: int, run: list[ForecastHour], now: datetime, tz: ZoneInfo
) -> FreshAirSuggestion:
    start = run[0].start
    end = run[-1].start + timedelta(hours=1)
    ls, le = start.astimezone(tz), end.astimezone(tz)
    word = _day_word(ls.date(), now.astimezone(tz).date())
    text = (
        f"{streak_days} days indoors; {word} {ls:%H:%M}-{le:%H:%M} is dry and mild, "
        "and your calendar is free"
    )
    return FreshAirSuggestion(streak_days, FreshAirSlot(start, end), text)


def _forecast_hours(
    repo: Repository, now: datetime, *, include_later: bool = False
) -> list[ForecastHour]:
    """The latest stored forecast: 48 hours, or up to 120 with `include_later`."""
    records = [
        r
        for r in repo.list_records("weather_forecast", "forecast_snapshot", now - MAX_FORECAST_AGE)
        if r.payload.get("model") == FORECAST_MODEL
    ]
    if not records:
        return []
    latest = max(records, key=lambda r: r.observed_at)
    hours: list[ForecastHour] = []
    rows = list(latest.payload.get("hours", []))
    if include_later:
        rows += latest.payload.get("later_hours", [])
    for row in rows:
        try:
            hours.append(
                ForecastHour(
                    datetime.fromisoformat(row["time"]).replace(tzinfo=UTC),
                    float(row["temp_c"]),
                    float(row["precip_mm"]),
                    float(row["wind_kmh"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return hours


def get_fresh_air(repo: Repository, settings: Settings, clock: Clock) -> FreshAirResult:
    """The indoor streak and, past the threshold, one suggested outdoor slot."""
    now = clock.now()
    streak = get_indoor_streak(repo, settings, clock, 30)
    if streak.status != "ok":
        return FreshAirResult(None, None)
    events = list_events(repo, settings, clock)
    suggestion = suggest_slot(
        streak.streak_days,
        _forecast_hours(repo, now),
        events.events if events else [],
        now,
        ZoneInfo(settings.timezone),
    )
    return FreshAirResult(streak.streak_days, suggestion)
