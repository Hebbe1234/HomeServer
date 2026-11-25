"""Lifelog timeline: a normalized event model, one adapter per source, a merging query.

Only titles and short summaries leave an adapter, never raw payloads.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.history import completions_from_snapshots
from homeserver.queries import DEDUP_WINDOW, _day_bounds, _start_instant, list_events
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


def todoist_adapter(
    repo: Repository, settings: Settings, clock: Clock, start: datetime, end: datetime
) -> list[TimelineEvent]:
    """One event per completed task (title only), recorded or derived from snapshot changes."""
    tz = ZoneInfo(settings.timezone)
    done: list[tuple[str, datetime, str]] = []
    for r in repo.list_records_between("todoist", "task_completed", start, end):
        done.append((str(r.payload["id"]), r.observed_at, str(r.payload.get("content") or "")))
    seen: dict[str, list[datetime]] = {}
    for task_id, at, _ in done:
        seen.setdefault(task_id, []).append(at)
    snapshots = [
        (r.observed_at, list(r.payload["tasks"]))
        for r in repo.list_records_between(
            "todoist", "task_snapshot", start - timedelta(days=1), end + timedelta(days=1)
        )
    ]
    for c in completions_from_snapshots(snapshots):
        if not start <= c.completed_at < end:
            continue
        if not any(abs(c.completed_at - at) <= DEDUP_WINDOW for at in seen.get(c.task_id, [])):
            done.append((c.task_id, c.completed_at, c.content))
    return [
        TimelineEvent(
            time=at.astimezone(tz),
            source="todoist",
            kind="task_completed",
            title=content or "Task completed",
            summary="completed",
        )
        for _, at, content in done
        if start <= at < end
    ]


def garmin_adapter(
    repo: Repository, settings: Settings, clock: Clock, start: datetime, end: datetime
) -> list[TimelineEvent]:
    """Activities (name, type, distance, duration) and a daily summary of steps and resting HR."""
    tz = ZoneInfo(settings.timezone)
    events = []
    for r in repo.list_records_between("garmin", "activity", start, end):
        p = r.payload
        km = float(p.get("distance_m") or 0) / 1000
        minutes = round(float(p.get("duration_s") or 0) / 60)
        events.append(
            TimelineEvent(
                time=r.observed_at.astimezone(tz),
                source="garmin",
                kind="activity",
                title=str(p.get("name") or p.get("type") or "Activity"),
                summary=f"{p.get('type', 'activity')}, {km:.1f} km, {minutes} min",
            )
        )
    for r in repo.list_records_between("garmin", "daily_summary", start, end):
        steps, hr = r.payload.get("steps"), r.payload.get("resting_hr")
        parts = ([f"{int(steps)} steps"] if steps is not None else []) + (
            [f"resting HR {int(hr)}"] if hr is not None else []
        )
        if not parts:
            continue
        events.append(
            TimelineEvent(
                time=_day_bounds(date.fromisoformat(str(r.payload["day"])), tz)[0],
                source="garmin",
                kind="daily_summary",
                title="Daily summary",
                summary=", ".join(parts),
            )
        )
    return events


def library_adapter(
    repo: Repository, settings: Settings, clock: Clock, start: datetime, end: datetime
) -> list[TimelineEvent]:
    """Loans (by loan date), returns (gone between snapshots) and due dates up to today."""
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    snapshots = repo.list_records_between(
        "library", "library_snapshot", start - timedelta(days=90), end
    )
    loans: dict[str, dict[str, object]] = {}
    events = []
    previous: dict[str, str] = {}
    for s in snapshots:
        current = {str(x["id"]): str(x["title"]) for x in s.payload.get("loans", [])}
        if previous and start <= s.observed_at < end:
            for loan_id, title in previous.items():
                if loan_id not in current:
                    events.append(
                        TimelineEvent(
                            s.observed_at.astimezone(tz), "library", "return", title, "returned"
                        )
                    )
        previous = current
        for x in s.payload.get("loans", []):
            loans[str(x["id"])] = x
    for x in loans.values():
        title = str(x["title"])
        for kind, label, raw in (
            ("loan", "borrowed", x.get("loan_date")),
            ("due", "due", x.get("due")),
        ):
            if not raw:
                continue
            day = date.fromisoformat(str(raw))
            at = _day_bounds(day, tz)[0]
            if start <= at < end and (kind == "loan" or day <= today):
                events.append(TimelineEvent(at, "library", kind, title, label))
    return events


def github_adapter(
    repo: Repository, settings: Settings, clock: Clock, start: datetime, end: datetime
) -> list[TimelineEvent]:
    """Merged PRs per local day: the 24h count of the day's last fetch."""
    tz = ZoneInfo(settings.timezone)
    per_day: dict[date, int] = {}
    for r in repo.list_records_between("github", "dev_activity", start, end):
        per_day[r.observed_at.astimezone(tz).date()] = int(r.payload.get("merged_24h") or 0)
    return [
        TimelineEvent(
            time=_day_bounds(day, tz)[0],
            source="github",
            kind="merged_prs",
            title=f"{n} PR{'s' if n != 1 else ''} merged",
            summary=f"{n} merged in the last 24h",
        )
        for day, n in sorted(per_day.items())
        if n > 0
    ]


ADAPTERS: dict[str, Adapter] = {
    "weather": weather_adapter,
    "calendar": calendar_adapter,
    "todoist": todoist_adapter,
    "garmin": garmin_adapter,
    "library": library_adapter,
    "github": github_adapter,
}


@dataclass(frozen=True)
class TimelinePage:
    events: list[TimelineEvent]  # oldest first
    truncated: bool  # a per-source cap or the overall limit dropped events
    sources_missing: list[str]  # requested sources that failed or had no events in the range


def get_timeline_page(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    start: date,
    end: date,
    sources: Sequence[str] | None = None,
    limit: int = 200,
    per_source_limit: int = 50,
) -> TimelinePage:
    """Events from `start` to `end` (both local days, inclusive), oldest first.

    A failing adapter is logged and skipped. Each source contributes at most `per_source_limit`
    (earliest first) and the merged result at most `limit`.
    """
    tz = ZoneInfo(settings.timezone)
    lo = _day_bounds(start, tz)[0]
    hi = _day_bounds(end, tz)[1]
    names = list(ADAPTERS) if sources is None else [s for s in sources if s in ADAPTERS]
    merged: list[TimelineEvent] = []
    missing: list[str] = []
    truncated = False
    for name in names:
        try:
            found = ADAPTERS[name](repo, settings, clock, lo, hi)
        except Exception:
            logger.exception("timeline adapter %s failed", name)
            missing.append(name)
            continue
        if not found:
            missing.append(name)
        found.sort(key=lambda e: (e.time, e.title))
        truncated = truncated or len(found) > per_source_limit
        merged.extend(found[:per_source_limit])
    merged.sort(key=lambda e: (e.time, e.source, e.title))
    return TimelinePage(merged[:limit], truncated or len(merged) > limit, missing)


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
    """The events of `get_timeline_page` without the flags."""
    return get_timeline_page(
        repo, settings, clock, start, end, sources, limit, per_source_limit
    ).events
