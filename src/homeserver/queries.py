from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.base import Source
from homeserver.store.repo import Repository


@dataclass(frozen=True)
class WeatherResult:
    temperature_c: float
    wind_kmh: float
    weather_code: int
    as_of: datetime  # observation time, timezone-aware UTC
    stale: bool


def get_current_weather(repo: Repository, settings: Settings, clock: Clock) -> WeatherResult | None:
    """Latest stored observation, or None if there is none yet.

    Old data is still returned when fetches fail; it is just marked stale.
    """
    record = repo.latest_record("weather", "current")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)  # whatever the DB session timezone is
    max_age = timedelta(minutes=settings.weather_max_age_minutes)
    return WeatherResult(
        temperature_c=record.payload["temperature_c"],
        wind_kmh=record.payload["wind_kmh"],
        weather_code=record.payload["weather_code"],
        as_of=observed_at,
        stale=clock.now() - observed_at > max_age,
    )


@dataclass(frozen=True)
class TaskResult:
    id: str
    content: str
    due: str | None  # ISO date or datetime
    priority: int  # 1 (normal) .. 4 (urgent)
    project_id: str


@dataclass(frozen=True)
class TaskListResult:
    tasks: list[TaskResult]  # soonest due first, undated last
    as_of: datetime  # time of the snapshot, timezone-aware UTC
    stale: bool


def get_tasks(repo: Repository, settings: Settings, clock: Clock) -> TaskListResult | None:
    """Active tasks from the latest Todoist snapshot, or None if there is none yet."""
    record = repo.latest_record("todoist", "task_snapshot")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)
    tasks = [
        TaskResult(
            id=t["id"],
            content=t["content"],
            due=t.get("due"),
            priority=t["priority"],
            project_id=t["project_id"],
        )
        for t in record.payload["tasks"]
    ]
    # Dated tasks first by due day, then urgent first, then by due time and text for a stable
    # order; undated tasks last.
    tasks.sort(
        key=lambda t: (t.due is None, (t.due or "")[:10], -t.priority, t.due or "", t.content, t.id)
    )
    max_age = timedelta(minutes=settings.todoist_max_age_minutes)
    return TaskListResult(tasks=tasks, as_of=observed_at, stale=clock.now() - observed_at > max_age)


@dataclass(frozen=True)
class EventResult:
    id: str
    summary: str
    start: str  # ISO datetime, or ISO date for all-day events
    end: str
    all_day: bool


@dataclass(frozen=True)
class EventListResult:
    events: list[EventResult]  # chronological
    as_of: datetime  # time of the snapshot, timezone-aware UTC
    stale: bool


def _start_instant(event: EventResult) -> datetime:
    """Sort key: all-day dates count as midnight UTC, datetimes without offset as UTC."""
    moment = datetime.fromisoformat(event.start)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def list_events(repo: Repository, settings: Settings, clock: Clock) -> EventListResult | None:
    """Events from the latest Google Calendar snapshot, or None if there is none yet."""
    record = repo.latest_record("gcal", "event_snapshot")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)
    events = [
        EventResult(
            id=e["id"], summary=e["summary"], start=e["start"], end=e["end"], all_day=e["all_day"]
        )
        for e in record.payload["events"]
    ]
    events.sort(key=lambda e: (_start_instant(e), e.summary, e.id))
    max_age = timedelta(minutes=settings.gcal_max_age_minutes)
    return EventListResult(
        events=events, as_of=observed_at, stale=clock.now() - observed_at > max_age
    )


@dataclass(frozen=True)
class SourceStatusResult:
    """Fetch health of one source. Datetimes are timezone-aware UTC."""

    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None
    stale: bool  # never succeeded, or the last success is older than the source's max age


def _utc(value: datetime | None) -> datetime | None:
    return value.astimezone(UTC) if value is not None else None


def get_source_statuses(
    repo: Repository, clock: Clock, sources: Sequence[Source]
) -> list[SourceStatusResult]:
    """Status of each given source, in the given order (sources that never ran included)."""
    now = clock.now()
    results: list[SourceStatusResult] = []
    for source in sources:
        status = repo.get_status(source.name)
        last_success = _utc(status.last_success) if status else None
        stale = last_success is None or now - last_success > timedelta(
            minutes=source.max_age_minutes
        )
        results.append(
            SourceStatusResult(
                source=source.name,
                last_success=last_success,
                last_error=status.last_error if status else None,
                last_attempt=_utc(status.last_attempt) if status else None,
                stale=stale,
            )
        )
    return results
