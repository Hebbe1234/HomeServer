"""Lifelog timeline: a normalized event model, one adapter per source, a merging query.

Only titles and short summaries leave an adapter, never raw payloads.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import _day_bounds, _start_instant, list_events
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TimelineEvent:
    time: datetime  # timezone-aware, local to the home timezone
    source: str
    kind: str
    title: str
    summary: str


Adapter = Callable[[Repository, Settings, Clock, datetime, datetime], list[TimelineEvent]]

# WMO codes (Open-Meteo): (severity, label). The highest severity of a day is its condition.
_CONDITIONS: dict[int, tuple[int, str]] = {
    0: (0, "clear sky"),
    1: (0, "mainly clear"),
    2: (1, "partly cloudy"),
    3: (1, "overcast"),
    45: (2, "fog"),
    48: (2, "rime fog"),
    51: (3, "light drizzle"),
    53: (3, "drizzle"),
    55: (3, "heavy drizzle"),
    61: (4, "light rain"),
    63: (4, "rain"),
    65: (4, "heavy rain"),
    80: (4, "light showers"),
    81: (4, "showers"),
    82: (4, "heavy showers"),
    56: (5, "freezing drizzle"),
    57: (5, "heavy freezing drizzle"),
    66: (5, "freezing rain"),
    67: (5, "heavy freezing rain"),
    71: (6, "light snow"),
    73: (6, "snow"),
    75: (6, "heavy snow"),
    77: (6, "snow grains"),
    85: (6, "light snow showers"),
    86: (6, "heavy snow showers"),
    95: (7, "thunderstorm"),
    96: (7, "thunderstorm with hail"),
    99: (7, "thunderstorm with heavy hail"),
}
_UNKNOWN = (0, "unknown conditions")


def _fmt_temp(value: float) -> str:
    return f"{value:.0f}°C"


def weather_adapter(
    repo: Repository, settings: Settings, clock: Clock, start: datetime, end: datetime
) -> list[TimelineEvent]:
    """One event per local day, derived from stored current observations."""
    tz = ZoneInfo(settings.timezone)
    days: dict[date, list[tuple[float, int]]] = {}
    for r in repo.list_records_between(
        "weather", "current", start.astimezone(UTC), end.astimezone(UTC)
    ):
        local = r.observed_at.astimezone(tz).date()
        days.setdefault(local, []).append(
            (float(r.payload["temperature_c"]), int(r.payload["weather_code"]))
        )
    events = []
    for day, obs in sorted(days.items()):
        temps = [t for t, _ in obs]
        _, label = max((_CONDITIONS.get(c, _UNKNOWN) for _, c in obs), key=lambda x: x[0])
        events.append(
            TimelineEvent(
                time=_day_bounds(day, tz)[0],
                source="weather",
                kind="weather_day",
                title=label.capitalize(),
                summary=f"{label}, high {_fmt_temp(max(temps))}, low {_fmt_temp(min(temps))}",
            )
        )
    return events


def calendar_adapter(
    repo: Repository, settings: Settings, clock: Clock, start: datetime, end: datetime
) -> list[TimelineEvent]:
    """Events of the latest stored calendar snapshot that start in [start, end)."""
    tz = ZoneInfo(settings.timezone)
    result = list_events(repo, settings, clock)
    if result is None:
        return []
    events = []
    for e in result.events:
        if e.all_day:
            at = _day_bounds(date.fromisoformat(e.start[:10]), tz)[0]
        else:
            at = _start_instant(e).astimezone(tz)
        if not start <= at < end:
            continue
        events.append(
            TimelineEvent(
                time=at,
                source="calendar",
                kind="event",
                title=e.summary,
                summary="all_day" if e.all_day else f"{at:%H:%M}-{_end_time(e.end, tz)}",
            )
        )
    return events


def _end_time(end: str, tz: ZoneInfo) -> str:
    moment = datetime.fromisoformat(end)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return f"{moment.astimezone(tz):%H:%M}"


ADAPTERS: dict[str, Adapter] = {"weather": weather_adapter, "calendar": calendar_adapter}


def get_timeline(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    start: date,
    end: date,
    sources: Sequence[str] | None = None,
    limit: int = 200,
    per_source_limit: int = 50,
) -> list[TimelineEvent]:
    """Events from `start` to `end` (both local days, inclusive), oldest first.

    A failing adapter is logged and skipped. Each source contributes at most `per_source_limit`
    (earliest first) and the merged result at most `limit`.
    """
    tz = ZoneInfo(settings.timezone)
    lo = _day_bounds(start, tz)[0]
    hi = _day_bounds(end, tz)[1]
    names = list(ADAPTERS) if sources is None else [s for s in sources if s in ADAPTERS]
    merged: list[TimelineEvent] = []
    for name in names:
        try:
            found = ADAPTERS[name](repo, settings, clock, lo, hi)
        except Exception:
            logger.exception("timeline adapter %s failed", name)
            continue
        found.sort(key=lambda e: (e.time, e.title))
        merged.extend(found[:per_source_limit])
    merged.sort(key=lambda e: (e.time, e.source, e.title))
    return merged[:limit]
