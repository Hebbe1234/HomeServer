"""Slow-drive explainer: is a commute sample clearly slower than usual, and what likely caused it?

Pure functions only (no database). The nightly job feeds them stored commute samples, What's on
events, hourly weather and day kinds. The cause is the first match in the order event, weather,
day kind; when nothing matches the answer is None (the caller says "no known cause").
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

SLOW_VERDICTS = frozenset({"slower", "much_slower"})
BIG_VENUES = ("Gigantium", "AKKC", "Nordkraft", "Skraaen")
VENUE_ALIASES = {"Aalborg Kongres & Kultur Center": "AKKC"}  # as the What's on adapters name them
EVENT_START_MIN_BEFORE = 15  # event starts this many minutes after the sample ...
EVENT_START_MAX_BEFORE = 90  # ... up to this many
EVENT_END_MAX_AFTER = 45  # event ended up to this many minutes before the sample
EVENT_DEFAULT_DURATION = timedelta(hours=2, minutes=30)
RAIN_MM_PER_HOUR = 1.0
FREEZING_C = 0.0
SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})  # WMO snow fall / snow showers

CauseKind = Literal["event", "weather", "day_kind"]


@dataclass(frozen=True)
class Cause:
    kind: CauseKind
    label: str
    venue: str | None
    minutes_lost: float


@dataclass(frozen=True)
class SlowEvent:
    title: str
    venue: str
    start: datetime
    end: datetime | None = None


@dataclass(frozen=True)
class WeatherHour:
    precip_mm: float | None
    temperature_c: float | None = None
    weather_code: int | None = None


def big_venue(venue: str) -> str | None:
    """The canonical big-venue name for an event's venue text ("Nordkraft: Foo" -> "Nordkraft")."""
    base = venue.split(":", 1)[0].strip()
    name = VENUE_ALIASES.get(base, base)
    return name if name in BIG_VENUES else None


def detect_slow_drive(
    sample_seconds: float, typical_seconds: float | None, verdict: str
) -> float | None:
    """Minutes lost against the slot's typical median, or None when the drive is not slow.

    Only the existing commute verdicts `slower` and `much_slower` count; `learning`, `normal`
    and `lighter` never do.
    """
    if verdict not in SLOW_VERDICTS or typical_seconds is None:
        return None
    return round((sample_seconds - typical_seconds) / 60, 1)


def _event_cause(
    sample_time: datetime, events: Sequence[SlowEvent], minutes_lost: float
) -> Cause | None:
    best: tuple[datetime, SlowEvent, str] | None = None
    for ev in events:
        venue = big_venue(ev.venue)
        if venue is None:
            continue
        until_start = ev.start - sample_time
        starts_soon = (
            timedelta(minutes=EVENT_START_MIN_BEFORE)
            <= until_start
            <= timedelta(minutes=EVENT_START_MAX_BEFORE)
        )
        end = ev.end if ev.end is not None else ev.start + EVENT_DEFAULT_DURATION
        since_end = sample_time - end
        just_ended = timedelta(0) <= since_end <= timedelta(minutes=EVENT_END_MAX_AFTER)
        if (starts_soon or just_ended) and (best is None or ev.start < best[0]):
            best = (ev.start, ev, venue)
    if best is None:
        return None
    _, ev, venue = best
    local = ev.start.astimezone(sample_time.tzinfo) if sample_time.tzinfo else ev.start
    return Cause("event", f"{ev.title} at {venue} {local:%H:%M}", venue, minutes_lost)


def _weather_cause(weather: WeatherHour | None, minutes_lost: float) -> Cause | None:
    if weather is None:
        return None
    precip = weather.precip_mm or 0.0
    if weather.weather_code in SNOW_CODES:
        return Cause("weather", "snow", None, minutes_lost)
    if weather.temperature_c is not None and weather.temperature_c <= FREEZING_C and precip > 0:
        return Cause("weather", "snow or ice", None, minutes_lost)
    if precip >= RAIN_MM_PER_HOUR:
        return Cause("weather", "rain", None, minutes_lost)
    return None


def candidate_causes(
    sample_time: datetime,
    events: Sequence[SlowEvent],
    weather_hour: WeatherHour | None,
    day_kinds: Sequence[str],
    minutes_lost: float,
) -> Cause | None:
    """The single most likely cause of a slow drive, or None. Event beats weather beats day kind.

    `day_kinds` are labels for the sample's date (holiday, bridge day, school break); the first
    one is used. Callers must only ask for slow drives (see `detect_slow_drive`).
    """
    cause = _event_cause(sample_time, events, minutes_lost)
    if cause is None:
        cause = _weather_cause(weather_hour, minutes_lost)
    if cause is None and day_kinds:
        cause = Cause("day_kind", day_kinds[0], None, minutes_lost)
    return cause
