"""Errand walks: turn a library return or pickup into one concrete walk in the next 48 h.

The rule is a pure function over the loans and reservations, the branch table, the hourly
forecast, the calendar, away windows and Garmin steps; `get_errand_walk` loads those from the
store. The slot logic is fresh-air's (dry, mild, calm, daylight, free of calendar events).
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.away import AwayWindow
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.fresh_air import (
    DAY_FIRST_HOUR,
    DAY_LAST_HOUR,
    HORIZON,
    ForecastHour,
    _busy,
    _forecast_hours,
    _is_good,
)
from homeserver.library_branches import BRANCHES, Branch, find_branch
from homeserver.queries import (
    EventResult,
    LoanResult,
    ReservationResult,
    away_windows,
    get_library,
    list_events,
)
from homeserver.store.repo import Repository

DUE_WITHIN_DAYS = 4
DETOUR_FACTOR = 1.3
WALK_KMH = 4.5
STEPS_PER_KM = 1300
EARTH_RADIUS_KM = 6371.0088
BASELINE_DAYS = 7
RECENT_DAYS = 3


@dataclass(frozen=True)
class ErrandItem:
    title: str
    kind: str  # "loan" or "reservation"
    by: date  # due date, or pickup-by date


@dataclass(frozen=True)
class ErrandWalk:
    branch: str
    distance_km: float  # one way, with the detour factor
    round_trip_km: float
    walk_minutes: int  # round trip
    starts_at: datetime  # aware UTC
    ends_at: datetime
    items: list[ErrandItem]
    steps: int  # estimated steps the walk adds
    step_deficit: int | None  # steps short of the usual over the last days; None without data


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def walking_km(branch: Branch, home_lat: float, home_lon: float) -> float:
    """One-way walking distance: straight line times the detour factor."""
    return haversine_km(home_lat, home_lon, branch.lat, branch.lon) * DETOUR_FACTOR


def step_deficit(daily_steps: Mapping[date, int], today: date) -> int | None:
    """Steps short of the 7-day daily average over the last 3 completed days; None w/o data.

    The baseline is the mean of the completed days (up to 7) before today; days without data
    are skipped. Surplus days offset deficits, and the result never goes below zero.
    """
    days = [today - timedelta(days=i) for i in range(1, BASELINE_DAYS + 1)]
    base = [daily_steps[d] for d in days if d in daily_steps]
    recent = [daily_steps[d] for d in days[:RECENT_DAYS] if d in daily_steps]
    if len(base) < RECENT_DAYS or not recent:
        return None
    return max(0, round(sum(base) / len(base) * len(recent) - sum(recent)))


def _free_window(
    hours: Sequence[ForecastHour],
    events: Sequence[EventResult],
    away: Sequence[AwayWindow],
    now: datetime,
    tz: ZoneInfo,
    needed: int,
) -> tuple[datetime, datetime] | None:
    """First run of `needed` consecutive good, free daylight hours within 48 h."""
    busy = _busy(events, tz) + [(w.start, w.end) for w in away]
    now_utc = now.astimezone(UTC)
    hour = timedelta(hours=1)
    run: list[ForecastHour] = []
    for h in sorted(hours, key=lambda h: h.start):
        end = h.start + hour
        ok = (
            h.start >= now_utc
            and end <= now_utc + HORIZON
            and DAY_FIRST_HOUR <= h.start.astimezone(tz).hour < DAY_LAST_HOUR
            and _is_good(h)
            and not any(a < end and h.start < b for a, b in busy)
        )
        if not ok:
            run = []
            continue
        if run and h.start != run[-1].start + hour:
            run = []
        run.append(h)
        if len(run) == needed:
            return run[0].start, end
    return None


def _items(
    loans: Sequence[LoanResult],
    reservations: Sequence[ReservationResult],
    today: date,
) -> list[tuple[ErrandItem, Branch | None]]:
    """Loans due within 4 days (or overdue) and ready reservations; None branch = any branch."""
    soon = today + timedelta(days=DUE_WITHIN_DAYS)
    out: list[tuple[ErrandItem, Branch | None]] = [
        (ErrandItem(x.title, "loan", x.due), None) for x in loans if x.due <= soon
    ]
    for r in reservations:
        if r.state != "ready":
            continue
        branch = find_branch(r.pickup_branch)
        if branch is None:
            continue  # unknown branch: no coordinates, so no walk
        out.append((ErrandItem(r.title, "reservation", r.pickup_by or soon), branch))
    return out


def errand_walk(
    loans: Sequence[LoanResult],
    reservations: Sequence[ReservationResult],
    home: tuple[float, float],
    hours: Sequence[ForecastHour],
    events: Sequence[EventResult],
    away: Sequence[AwayWindow],
    daily_steps: Mapping[date, int],
    now: datetime,
    tz: ZoneInfo,
    max_km: float,
) -> ErrandWalk | None:
    """One trip (branch, distance, dry free window, items, steps) or None."""
    now_utc = now.astimezone(UTC)
    if any(w.start <= now_utc < w.end for w in away):
        return None
    today = now.astimezone(tz).date()
    items = _items(loans, reservations, today)
    if not items:
        return None
    reachable = sorted(
        ((d, b) for b in BRANCHES if (d := walking_km(b, *home)) <= max_km),
        key=lambda t: t[0],
    )
    if not reachable:
        return None
    nearest = reachable[0][1]
    pickups = {b.name for _, b in items if b is not None}
    # Loans are returned at a pickup branch when one is going anyway, else at the nearest.
    by_branch: dict[str, list[ErrandItem]] = {}
    for item, branch in items:
        if branch is None:
            branch = next((b for _, b in reachable if b.name in pickups), nearest)
        by_branch.setdefault(branch.name, []).append(item)
    distance = {b.name: d for d, b in reachable}
    candidates = sorted(
        (
            (min(i.by for i in its), distance[name], name)
            for name, its in by_branch.items()
            if name in distance
        )
    )
    deficit = step_deficit(daily_steps, today)
    for _, km, name in candidates:
        minutes = round(2 * km / WALK_KMH * 60)
        needed = max(1, math.ceil(minutes / 60))
        window = _free_window(hours, events, away, now, tz, needed)
        if window is None:
            continue
        return ErrandWalk(
            branch=name,
            distance_km=round(km, 2),
            round_trip_km=round(2 * km, 2),
            walk_minutes=minutes,
            starts_at=window[0],
            ends_at=window[1],
            items=sorted(by_branch[name], key=lambda i: (i.by, i.title)),
            steps=round(2 * km * STEPS_PER_KM),
            step_deficit=deficit,
        )
    return None


def _daily_steps(repo: Repository, now: datetime) -> dict[date, int]:
    out: dict[date, int] = {}
    since = now - timedelta(days=BASELINE_DAYS + 2)
    for r in repo.list_records("garmin", "daily_summary", since):
        steps = r.payload.get("steps")
        if isinstance(steps, int | float):
            try:
                out[date.fromisoformat(r.external_id)] = int(steps)
            except ValueError:
                continue
    return out


def get_errand_walk(repo: Repository, settings: Settings, clock: Clock) -> ErrandWalk | None:
    """The one suggested errand walk from the stored library, forecast, calendar and steps."""
    library = get_library(repo, settings, clock)
    if library is None:
        return None
    now = clock.now()
    events = list_events(repo, settings, clock)
    return errand_walk(
        library.loans,
        library.reservations,
        (settings.home_lat, settings.home_lon),
        _forecast_hours(repo, now),
        events.events if events else [],
        away_windows(repo, settings, clock),
        _daily_steps(repo, now),
        now,
        ZoneInfo(settings.timezone),
        settings.errand_max_km,
    )


def _day_word(day: date, today: date) -> str:
    if day == today:
        return "today"
    if day == today + timedelta(days=1):
        return "tomorrow"
    return day.strftime("%a")


def errand_walk_text(walk: ErrandWalk, now: datetime, tz: ZoneInfo) -> str:
    """The one-line suggestion shown on the Library card, in get_library and in the brief."""
    start, end = walk.starts_at.astimezone(tz), walk.ends_at.astimezone(tz)
    day = _day_word(start.date(), now.astimezone(tz).date())
    returns = [i.title for i in walk.items if i.kind == "loan"]
    pickups = [i.title for i in walk.items if i.kind == "reservation"]
    tasks = []
    if returns:
        tasks.append(f"return {', '.join(returns)}")
    if pickups:
        tasks.append(f"collect {', '.join(pickups)}")
    text = (
        f"Errand walk {day} {start:%H:%M}-{end:%H:%M} to {walk.branch}: "
        f"{' and '.join(tasks)} ({walk.round_trip_km:g} km, about {walk.steps:,} steps"
    )
    if walk.step_deficit:
        text += f", {walk.step_deficit:,} short of usual"
    return text + ")."


def get_errand_walk_text(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    """The suggestion line, or None when there is no walk to suggest."""
    walk = get_errand_walk(repo, settings, clock)
    if walk is None:
        return None
    return errand_walk_text(walk, clock.now(), ZoneInfo(settings.timezone))
