"""Owner presence from the router's `presence_change` records.

The owner's devices (`presence_device_macs`) are home while any one of them is online. A phone that
sleeps on the Wi-Fi drops off for a few minutes, so an offline gap shorter than GRACE is ignored; a
remaining gap counts as an away block only from MIN_AWAY. The indoor streak is the number of local
days since the last away block.
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

GRACE = timedelta(minutes=20)
MIN_AWAY = timedelta(minutes=30)
LOOKBACK_MARGIN = timedelta(days=2)


@dataclass(frozen=True)
class PresenceChange:
    mac: str
    online: bool
    at: datetime


@dataclass(frozen=True)
class IndoorStreak:
    status: str  # "ok" or "unknown" (no device configured or no history yet)
    streak_days: int | None = None
    last_away_end: datetime | None = None
    longest_streak_days: int | None = None
    days_out: int | None = None
    days_observed: int | None = None
    period_days: int | None = None


def away_blocks(
    changes: Sequence[PresenceChange],
    now: datetime,
    grace: timedelta = GRACE,
    min_away: timedelta = MIN_AWAY,
) -> list[tuple[datetime, datetime]]:
    """Away blocks (start, end) of at least `min_away`; an ongoing absence ends at `now`."""
    online: set[str] = set()
    home_since: datetime | None = None
    home: list[tuple[datetime, datetime]] = []
    for c in sorted(changes, key=lambda c: c.at):
        was_home = bool(online)
        if c.online:
            online.add(c.mac)
        else:
            online.discard(c.mac)
        if online and not was_home:
            home_since = c.at
        elif was_home and not online and home_since is not None:
            home.append((home_since, c.at))
            home_since = None
    if home_since is not None:
        home.append((home_since, now))  # home right now: no trailing absence
    blocks: list[tuple[datetime, datetime]] = []
    gaps = [(a[1], b[0]) for a, b in itertools.pairwise(home)]
    if home and home_since is None:
        gaps.append((home[-1][1], now))  # absent since the last departure
    for start, end in gaps:
        if end - start >= grace and end - start >= min_away:
            blocks.append((start, end))
    return blocks


def _days(start: datetime, end: datetime, tz: ZoneInfo) -> list[date]:
    first = start.astimezone(tz).date()
    last = (end - timedelta(microseconds=1)).astimezone(tz).date()
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def indoor_streak(
    changes: Sequence[PresenceChange], now: datetime, tz: ZoneInfo, period_days: int
) -> IndoorStreak:
    if not changes:
        return IndoorStreak(status="unknown")
    today = now.astimezone(tz).date()
    first = min(c.at for c in changes).astimezone(tz).date()
    blocks = away_blocks(changes, now)
    out: set[date] = set()
    for start, end in blocks:
        out.update(_days(start, end, tz))
    streak = (today - (max(out) if out else first)).days
    window_start = max(today - timedelta(days=period_days - 1), first)
    longest = run = 0
    observed = 0
    day = window_start
    while day <= today:
        observed += 1
        run = 0 if day in out else run + 1
        longest = max(longest, run)
        day += timedelta(days=1)
    return IndoorStreak(
        status="ok",
        streak_days=max(streak, 0),
        last_away_end=blocks[-1][1] if blocks else None,
        longest_streak_days=longest,
        days_out=sum(1 for d in out if window_start <= d <= today),
        days_observed=observed,
        period_days=period_days,
    )


def owner_changes(repo: Repository, settings: Settings, since: datetime) -> list[PresenceChange]:
    """Presence changes of the owner's devices since `since` (empty without configured devices)."""
    macs = set(settings.presence_device_mac_list)
    if not macs:
        return []
    return [
        PresenceChange(r.payload["mac"].lower(), bool(r.payload["online"]), r.observed_at)
        for r in repo.list_records("network", "presence_change", since)
        if r.payload.get("mac", "").lower() in macs
    ]


def get_indoor_streak(
    repo: Repository, settings: Settings, clock: Clock, period_days: int = 30
) -> IndoorStreak:
    now = clock.now()
    since = now - timedelta(days=period_days) - LOOKBACK_MARGIN
    changes = owner_changes(repo, settings, since)
    return indoor_streak(changes, now, ZoneInfo(settings.timezone), period_days)
