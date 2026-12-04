"""Light budget: the best daylight slot of a short winter day.

`best_light` is a pure function over the free calendar gaps, the daylight window and the hourly
cloud cover; `get_light` loads those from the store. A slot is a free stretch of at least 15
minutes between sunrise and sunset, cut at the hour boundaries of the cloud forecast. Ranking:
lowest cloud cover, then the longer stretch, then the earlier one, so the answer is deterministic.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.presence import away_blocks, owner_changes
from homeserver.queries import list_events
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

MIN_SLOT = timedelta(minutes=15)
UNKNOWN_CLOUD_RANK = 101.0  # hours without a forecast rank after any known cloud cover
NO_SLOT_TEXT = "No free daylight today"


@dataclass(frozen=True)
class CloudHour:
    start: datetime  # aware UTC, the hour starts here
    pct: float


@dataclass(frozen=True)
class FreeBusy:
    start: datetime  # aware
    end: datetime


@dataclass(frozen=True)
class LightSlot:
    starts_at: datetime  # aware UTC
    ends_at: datetime
    cloud_pct: float | None
    free_minutes: int
    text: str


def _free_gaps(
    start: datetime, end: datetime, busy: list[FreeBusy]
) -> list[tuple[datetime, datetime]]:
    gaps: list[tuple[datetime, datetime]] = []
    cursor = start
    for b in sorted(busy, key=lambda b: (b.start, b.end)):
        if b.end <= cursor:
            continue
        if b.start >= end:
            break
        if b.start > cursor:
            gaps.append((cursor, b.start))
        cursor = max(cursor, b.end)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def best_light(
    cloud: list[CloudHour],
    busy: list[FreeBusy],
    sunrise: datetime,
    sunset: datetime,
    now: datetime,
    tz: ZoneInfo,
) -> LightSlot | None:
    """The best free daylight stretch from `now` until sunset, or None when there is none."""
    start = max(sunrise, now).astimezone(UTC)
    end = sunset.astimezone(UTC)
    if start >= end:
        return None
    by_hour = {h.start.astimezone(UTC): h.pct for h in cloud}
    best: tuple[tuple[float, timedelta, datetime], datetime, datetime, float | None] | None = None
    for gap_start, gap_end in _free_gaps(start, end, busy):
        cursor = gap_start.astimezone(UTC)
        while cursor < gap_end:
            hour = cursor.replace(minute=0, second=0, microsecond=0)
            piece_end = min(gap_end.astimezone(UTC), hour + timedelta(hours=1))
            length = piece_end - cursor
            if length >= MIN_SLOT:
                pct = by_hour.get(hour)
                key = (UNKNOWN_CLOUD_RANK if pct is None else pct, -length, cursor)
                if best is None or key < best[0]:
                    best = (key, cursor, piece_end, pct)
            cursor = piece_end
    if best is None:
        return None
    _, a, b, pct = best
    minutes = int((b - a).total_seconds() // 60)
    text = f"Best light: {a.astimezone(tz):%H:%M}-{b.astimezone(tz):%H:%M}"
    if pct is not None:
        text += f", {round(pct)}% cloud"
    text += f", {minutes} free minutes"
    return LightSlot(a, b, pct, minutes, text)


Status = Literal["slot", "no_slot", "long_daylight", "unknown"]


@dataclass(frozen=True)
class LightResult:
    status: Status
    daylight_hours: float | None
    text: str | None
    slot: LightSlot | None


def get_light(repo: Repository, settings: Settings, clock: Clock) -> LightResult:
    """Today's best daylight slot; only on short days (below `light_max_daylight_hours`)."""
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    today = now.astimezone(tz).date()
    weather = repo.latest_record("weather", "current")
    if weather is None:
        return LightResult("unknown", None, None, None)
    sun = None
    for row in weather.payload.get("daily", []):
        try:
            rise = datetime.fromisoformat(row["sunrise"])
            sset = datetime.fromisoformat(row["sunset"])
            hours = float(row["daylight_seconds"]) / 3600
        except (KeyError, TypeError, ValueError):
            continue
        if rise.astimezone(tz).date() == today:
            sun = (rise, sset, hours)
            break
    if sun is None:
        return LightResult("unknown", None, None, None)
    rise, sset, hours = sun
    if hours >= settings.light_max_daylight_hours:
        return LightResult("long_daylight", hours, None, None)
    cloud: list[CloudHour] = []
    for row in weather.payload.get("cloud_hours", []):
        try:
            t = datetime.fromisoformat(row["time"])
            cloud.append(CloudHour(t if t.tzinfo else t.replace(tzinfo=UTC), float(row["pct"])))
        except (KeyError, TypeError, ValueError):
            continue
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
    slot = best_light(cloud, busy, rise, sset, now, tz)
    if slot is None:
        return LightResult("no_slot", hours, NO_SLOT_TEXT, None)
    return LightResult("slot", hours, slot.text, slot)


# An absence of a day or more is a trip, not an outing: it never counts as time in daylight.
MAX_OUTING = timedelta(hours=24)
PRESENCE_LOOKBACK = timedelta(days=30)  # to know whether the owner was home when the week began
Window = tuple[datetime, datetime]


def overlap_minutes(away: Iterable[Window], daylight: Iterable[Window]) -> float:
    """Minutes of `away` intervals that lie inside `daylight` windows (both lists may touch)."""
    total = timedelta()
    day_list = list(daylight)
    for a_start, a_end in away:
        for d_start, d_end in day_list:
            lo, hi = max(a_start, d_start), min(a_end, d_end)
            if hi > lo:
                total += hi - lo
    return total.total_seconds() / 60


def daylight_windows(
    records: Iterable[Record], tz: ZoneInfo, first: date, last: date
) -> list[Window]:
    """Sunrise-sunset windows per local day in [first, last]; the newest record wins per day."""
    by_day: dict[date, Window] = {}
    for r in sorted(records, key=lambda r: r.observed_at):
        for row in r.payload.get("daily", []):
            try:
                rise = datetime.fromisoformat(row["sunrise"])
                sset = datetime.fromisoformat(row["sunset"])
            except (KeyError, TypeError, ValueError):
                continue
            day = rise.astimezone(tz).date()
            if first <= day <= last and sset > rise:
                by_day[day] = (rise.astimezone(UTC), sset.astimezone(UTC))
    return [by_day[d] for d in sorted(by_day)]


def weekly_outdoor_minutes(
    repo: Repository, settings: Settings, week_start: date, now: datetime
) -> float | None:
    """Estimated minutes outdoors in daylight in the Monday-Sunday week of `week_start`.

    The presence away blocks (phone off the Wi-Fi) intersected with sunrise-sunset; crude, so the
    figure is an estimate. None without presence history or stored daylight for the week.
    """
    tz = ZoneInfo(settings.timezone)
    first = datetime.combine(week_start, time.min, tzinfo=tz).astimezone(UTC)
    last_day = week_start + timedelta(days=6)
    end = datetime.combine(last_day + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    changes = [c for c in owner_changes(repo, settings, first - PRESENCE_LOOKBACK) if c.at < end]
    if not changes:
        return None
    # Records fetched up to a few days before the week already carry its sunrise and sunset.
    weather = repo.list_records_between(
        "weather", "current", first - timedelta(days=3), min(end, now)
    )
    windows = daylight_windows(weather, tz, week_start, last_day)
    if not windows:
        return None
    blocks = [
        (max(a, first), min(b, end, now))
        for a, b in away_blocks(changes, min(end, now))
        if b - a < MAX_OUTING
    ]
    return round(overlap_minutes([(a, b) for a, b in blocks if b > a], windows))
