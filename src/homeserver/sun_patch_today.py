"""Today's sun patches from the stored hourly irradiance, flagged against the free calendar.

`get_sun_patches` loads the configured windows, the latest stored weather record and the calendar
events; the geometry lives in `sun_patch.py` and the free-gap logic is shared with Light budget.
A patch is `free` when at least 15 minutes of it lie in a free calendar gap.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.light import MIN_SLOT, FreeBusy, free_gaps
from homeserver.queries import list_events
from homeserver.store.repo import Repository
from homeserver.sun_patch import parse_sun_windows, sun_patches

Status = Literal["off", "unknown", "none", "ok"]


@dataclass(frozen=True)
class SunPatch:
    window: str
    starts_at: datetime  # aware UTC
    ends_at: datetime
    minutes: int
    free: bool
    free_minutes: int  # minutes of the patch inside free calendar gaps
    free_from: datetime | None  # longest free stretch inside the patch
    free_until: datetime | None


@dataclass(frozen=True)
class SunPatchResult:
    status: Status
    patches: list[SunPatch]


def _hourly_dni(payload: dict[str, object], tz: ZoneInfo, today: object) -> dict[int, float]:
    rows = payload.get("sun_hours")
    by_hour: dict[int, float] = {}
    for row in rows if isinstance(rows, list) else []:
        try:
            moment = datetime.fromisoformat(row["time"])
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            local = moment.astimezone(tz)
            if local.date() == today:
                by_hour[local.hour] = float(row["dni"])
        except (KeyError, TypeError, ValueError):
            continue
    return by_hour


def get_sun_patches(repo: Repository, settings: Settings, clock: Clock) -> SunPatchResult:
    windows = parse_sun_windows(settings.sun_windows)
    if not windows:
        return SunPatchResult("off", [])
    weather = repo.latest_record("weather", "current")
    if weather is None:
        return SunPatchResult("unknown", [])
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    hourly = _hourly_dni(weather.payload, tz, today)
    if not hourly:
        return SunPatchResult("unknown", [])
    ranges = sun_patches(
        today, windows, hourly, settings.home_lat, settings.home_lon, settings.timezone
    )
    busy: list[FreeBusy] = []
    snapshot = list_events(repo, settings, clock)
    for e in snapshot.events if snapshot else []:
        if e.all_day:
            continue
        a, b = datetime.fromisoformat(e.start), datetime.fromisoformat(e.end)
        busy.append(
            FreeBusy(
                a if a.tzinfo else a.replace(tzinfo=tz), b if b.tzinfo else b.replace(tzinfo=tz)
            )
        )
    patches: list[SunPatch] = []
    for name, spans in ranges.items():
        for start, end in spans:
            gaps = free_gaps(start, end, busy)
            free_total = sum((b - a).total_seconds() for a, b in gaps) / 60
            best = max(gaps, key=lambda g: g[1] - g[0], default=None)
            free = best is not None and best[1] - best[0] >= MIN_SLOT
            patches.append(
                SunPatch(
                    window=name,
                    starts_at=start.astimezone(UTC),
                    ends_at=end.astimezone(UTC),
                    minutes=round((end - start).total_seconds() / 60),
                    free=free,
                    free_minutes=int(free_total),
                    free_from=best[0].astimezone(UTC) if free and best else None,
                    free_until=best[1].astimezone(UTC) if free and best else None,
                )
            )
    patches.sort(key=lambda p: (p.starts_at, p.window))
    return SunPatchResult("ok" if patches else "none", patches)


MIN_NOTE_MINUTES = 20  # shorter patches are not worth a line


def sun_patch_line(result: SunPatchResult, now: datetime, tz_name: str) -> str | None:
    """One line about the earliest patch that is long enough, not over and free per the
    calendar; None on grey days, with a busy calendar or when the feature is off."""
    tz = ZoneInfo(tz_name)
    for p in sorted(result.patches, key=lambda x: x.starts_at):
        if not p.free or p.free_from is None or p.free_until is None:
            continue
        if p.minutes < MIN_NOTE_MINUTES or p.ends_at <= now:
            continue
        a, b = p.starts_at.astimezone(tz), p.ends_at.astimezone(tz)
        f, u = p.free_from.astimezone(tz), p.free_until.astimezone(tz)
        return (
            f"Sun in the {p.window} {a:%H:%M}-{b:%H:%M}, clear sky. "
            f"Your calendar is free {f:%H:%M}-{u:%H:%M}: coffee in the sun?"
        )
    return None
