"""Nightly slow-drive job: explain the last 30 days of slow commute samples and store them.

A sample is slow when its commute verdict (against the median of its weekday and 30-minute slot,
holiday samples excluded) is `slower` or `much_slower`. Each slow drive becomes one
`commute / slow_drive` record keyed by direction and sample time, so a re-run overwrites rows
instead of adding any. Rows in the window that are no longer slow are removed. Missing weather or
events just mean the cause falls back to the day kind or to "no known cause".
"""

import asyncio
import logging
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import DayKind, day_kind, known_holidays
from homeserver.queries import commute_slot, commute_verdict
from homeserver.slow_drives import (
    SLOW_VERDICTS,
    SlowEvent,
    WeatherHour,
    candidate_causes,
    detect_slow_drive,
)
from homeserver.sources.base import Record
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository, SlowDrive

logger = logging.getLogger(__name__)

SOURCE = "commute"
KIND = "slow_drive"
WINDOW_DAYS = 30
TYPICAL_DAYS = 44  # samples older than the window still shape the typical times
NO_CAUSE_KIND = "none"
NO_CAUSE_LABEL = "no known cause"


def events_from_records(repo: Repository) -> list[SlowEvent]:
    events: list[SlowEvent] = []
    for r in repo.list_records("whats_on", "event"):
        try:
            start = datetime.fromisoformat(str(r.payload["start"]))
            raw_end = r.payload.get("end")
            end = datetime.fromisoformat(str(raw_end)) if raw_end else None
            if start.tzinfo is None or (end is not None and end.tzinfo is None):
                continue
            events.append(SlowEvent(str(r.payload["title"]), str(r.payload["venue"]), start, end))
        except (KeyError, ValueError):
            continue
    return events


def observed_weather_hours(repo: Repository, since: datetime) -> dict[str, WeatherHour]:
    """Observed hours keyed by their UTC hour ("YYYY-MM-DDTHH")."""
    hours: dict[str, WeatherHour] = {}
    for r in repo.list_records("weather_forecast", "observed_hours", since=since):
        rows: Any = r.payload.get("hours")
        if not isinstance(rows, list):
            continue
        for row in rows:
            try:
                hours[str(row["time"])[:13]] = WeatherHour(
                    precip_mm=float(row["precip_mm"]), temperature_c=float(row["temp_c"])
                )
            except (KeyError, TypeError, ValueError):
                continue
    return hours


def day_kind_labels(d: date, holidays: dict[date, str]) -> list[str]:
    kind = day_kind(d, holidays)
    if kind is DayKind.HOLIDAY:
        return [holidays.get(d) or "holiday"]
    if kind is DayKind.BRIDGE:
        return ["bridge day"]
    return []


def sync_slow_drives(repo: Repository, settings: Settings, clock: Clock) -> int:
    """Recompute the window's slow-drive records; returns how many are stored. Caller commits."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    window_start = now - timedelta(days=WINDOW_DAYS)
    samples = [
        (r, str(r.payload["direction"]), int(r.payload["travel_seconds"]))
        for r in repo.list_records(
            "commute", "drive_time", since=now - timedelta(days=TYPICAL_DAYS)
        )
        if "direction" in r.payload and "travel_seconds" in r.payload
    ]
    first_day = (now - timedelta(days=TYPICAL_DAYS)).astimezone(tz).date()
    last_day = now.astimezone(tz).date()
    holidays = known_holidays(repo.session, first_day, last_day)
    slots: dict[tuple[str, int, int], list[int]] = {}
    for r, direction, seconds in samples:
        local = r.observed_at.astimezone(tz)
        if local.date() in holidays:
            continue
        slots.setdefault((direction, local.weekday(), commute_slot(local)), []).append(seconds)
    events = events_from_records(repo)
    weather = observed_weather_hours(repo, window_start - timedelta(days=1))
    keep: set[str] = set()
    for r, direction, seconds in samples:
        if r.observed_at < window_start:
            continue
        local = r.observed_at.astimezone(tz)
        in_slot = slots.get((direction, local.weekday(), commute_slot(local)), [])
        typical = float(statistics.median(in_slot)) if in_slot else None
        verdict = commute_verdict(seconds, typical, len(in_slot))
        lost = detect_slow_drive(seconds, typical, verdict)
        if lost is None:
            continue
        hour = weather.get(r.observed_at.astimezone(UTC).strftime("%Y-%m-%dT%H"))
        cause = candidate_causes(local, events, hour, day_kind_labels(local.date(), holidays), lost)
        external_id = f"{direction}|{r.observed_at.astimezone(UTC).isoformat()}"
        keep.add(external_id)
        repo.upsert_record(
            Record(
                source=SOURCE,
                kind=KIND,
                external_id=external_id,
                payload={
                    "direction": direction,
                    "minutes_lost": lost,
                    "cause_kind": cause.kind if cause else NO_CAUSE_KIND,
                    "cause_label": cause.label if cause else NO_CAUSE_LABEL,
                    "venue": cause.venue if cause else None,
                },
                observed_at=r.observed_at,
            )
        )
    repo.session.execute(
        delete(RecordRow).where(
            RecordRow.source == SOURCE,
            RecordRow.kind == KIND,
            RecordRow.observed_at >= window_start,
            RecordRow.external_id.not_in(keep),
        )
    )
    return len(keep)


@dataclass(frozen=True)
class DriveCause:
    cause: str  # label, "no known cause" when the drive is slow but nothing matches
    minutes_lost: float


def drive_cause(
    repo: Repository,
    settings: Settings,
    direction: str,
    observed_at: datetime,
    verdict: str | None,
    delta_seconds: float | None,
) -> DriveCause | None:
    """The cause of one slow drive, or None when the drive is not slow.

    Uses the stored nightly record when there is one; today's drive has none yet, so it is
    explained live with the same rules.
    """
    if verdict not in SLOW_VERDICTS or delta_seconds is None:
        return None
    key = f"{direction}|{observed_at.astimezone(UTC).isoformat()}"
    for r in repo.list_records_between(
        SOURCE, KIND, observed_at, observed_at + timedelta(seconds=1)
    ):
        if r.external_id == key:
            return DriveCause(str(r.payload["cause_label"]), float(r.payload["minutes_lost"]))
    tz = ZoneInfo(settings.timezone)
    local = observed_at.astimezone(tz)
    lost = round(delta_seconds / 60, 1)
    holidays = known_holidays(repo.session, local.date(), local.date())
    weather = observed_weather_hours(repo, observed_at - timedelta(days=1))
    hour = weather.get(observed_at.astimezone(UTC).strftime("%Y-%m-%dT%H"))
    cause = candidate_causes(
        local, events_from_records(repo), hour, day_kind_labels(local.date(), holidays), lost
    )
    return DriveCause(cause.label if cause else NO_CAUSE_LABEL, lost)


@dataclass(frozen=True)
class CauseStat:
    cause: str  # venue, or the cause kind when there is no venue
    kind: str
    count: int
    avg_minutes_lost: float
    last_seen: datetime
    repeat: bool


REPEAT_MIN_COUNT = 3


def aggregate_causes(drives: list[SlowDrive]) -> list[CauseStat]:
    """Slow drives grouped by venue (or cause kind); `repeat` from 3 occurrences. Most first."""
    groups: dict[str, list[SlowDrive]] = {}
    for d in drives:
        groups.setdefault(d.venue or d.cause_kind, []).append(d)
    stats = [
        CauseStat(
            cause=key,
            kind=items[0].cause_kind,
            count=len(items),
            avg_minutes_lost=round(statistics.fmean(i.minutes_lost for i in items), 1),
            last_seen=max(i.observed_at for i in items),
            repeat=len(items) >= REPEAT_MIN_COUNT,
        )
        for key, items in groups.items()
    ]
    stats.sort(key=lambda c: (-c.count, -c.avg_minutes_lost, c.cause))
    return stats


def get_commute_causes(repo: Repository, clock: Clock, weeks: int) -> list[CauseStat]:
    return aggregate_causes(repo.list_slow_drives(clock.now() - timedelta(weeks=weeks)))


def make_slow_drives_job(
    settings: Settings, open_repo: Callable[..., Any], clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            sync_slow_drives(repo, settings, clock)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("slow drive job failed")

    return job
