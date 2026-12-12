"""Company ledger rules: visits from unknown devices and shared meals from the calendar.

Pure functions, no I/O. An unknown device (not marked known) that stays online 90+ minutes in the
evening window while an owner device is home counts as one visit. A calendar event with other
attendees in a meal window (or with a meal keyword) is a shared meal. A meal overlapping a visit the
same evening is counted once, as the evening with company. Guest MACs leave this module only as
salted HMAC hashes, never raw (randomised MACs simply show up as new guests).
"""

import hashlib
import hmac
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.presence import GRACE, PresenceChange

MIN_VISIT = timedelta(minutes=90)
EVENING_START = time(17, 0)
EVENING_END = time(23, 0)
MEAL_WINDOWS = ((time(11, 30), time(13, 30)), (time(17, 30), time(21, 0)))
MEAL_KEYWORDS = ("middag", "frokost", "aftensmad", "café", "cafe", "restaurant")

Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Visit:
    day: date
    start: datetime
    end: datetime
    guest_hash: str

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass(frozen=True)
class MealEvent:
    start: datetime
    end: datetime
    title: str = ""
    location: str = ""
    other_attendees: int = 0
    all_day: bool = False
    declined: bool = False


@dataclass(frozen=True)
class SharedMeal:
    day: date
    start: datetime
    end: datetime


@dataclass(frozen=True)
class CompanyDay:
    day: date
    evenings_with_company: bool
    shared_meals: int
    visit_minutes: int
    guest_hashes: tuple[str, ...] = ()


def hash_mac(mac: str, secret: str) -> str:
    """Salted, stable, non-reversible id for a guest MAC (HMAC-SHA256, truncated)."""
    digest = hmac.new(secret.encode(), mac.strip().lower().encode(), hashlib.sha256)
    return digest.hexdigest()[:16]


def online_intervals(
    changes: Sequence[PresenceChange], now: datetime, grace: timedelta = GRACE
) -> dict[str, list[Interval]]:
    """Per-MAC online intervals; offline gaps shorter than `grace` are bridged."""
    by_mac: dict[str, list[PresenceChange]] = defaultdict(list)
    for c in changes:
        by_mac[c.mac.lower()].append(c)
    out: dict[str, list[Interval]] = {}
    for mac, cs in by_mac.items():
        raw: list[Interval] = []
        since: datetime | None = None
        for c in sorted(cs, key=lambda c: c.at):
            if c.online and since is None:
                since = c.at
            elif not c.online and since is not None:
                raw.append((since, c.at))
                since = None
        if since is not None:
            raw.append((since, now))
        merged: list[Interval] = []
        for s, e in raw:
            if merged and s - merged[-1][1] < grace:
                merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
            else:
                merged.append((s, e))
        out[mac] = merged
    return out


def _union(intervals: Iterable[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for s, e in sorted(intervals):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
        else:
            merged.append((s, e))
    return merged


def _intersect(a: Sequence[Interval], b: Sequence[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for s1, e1 in a:
        for s2, e2 in b:
            s, e = max(s1, s2), min(e1, e2)
            if s < e:
                out.append((s, e))
    return sorted(out)


def _local_window(day: date, start: time, end: time, tz: ZoneInfo) -> Interval:
    return (datetime.combine(day, start, tz), datetime.combine(day, end, tz))


def _days_spanned(intervals: Iterable[Interval], tz: ZoneInfo) -> list[date]:
    days: set[date] = set()
    for s, e in intervals:
        d = s.astimezone(tz).date()
        last = e.astimezone(tz).date()
        while d <= last:
            days.add(d)
            d += timedelta(days=1)
    return sorted(days)


def visits(
    devices: Iterable[str],
    changes: Sequence[PresenceChange],
    owner_online_intervals: Sequence[Interval],
    known_macs: Collection[str],
    now: datetime,
    tz: ZoneInfo,
    secret: str,
) -> list[Visit]:
    """One visit per unknown device and evening with 90+ minutes online while the owner is home."""
    known = {m.lower() for m in known_macs}
    intervals = online_intervals(changes, now)
    owner = _union(owner_online_intervals)
    found: list[Visit] = []
    for mac in sorted({d.lower() for d in devices} - known):
        mine = intervals.get(mac, [])
        for day in _days_spanned(mine, tz):
            window = _local_window(day, EVENING_START, EVENING_END, tz)
            together = _intersect(_intersect(mine, [window]), owner)
            if not together:
                continue
            start, end = max(together, key=lambda i: i[1] - i[0])  # one continuous stay
            if end - start >= MIN_VISIT:
                found.append(Visit(day, start, end, hash_mac(mac, secret)))
    return sorted(found, key=lambda v: (v.start, v.guest_hash))


def _has_keyword(event: MealEvent) -> bool:
    text = f"{event.title} {event.location}".lower()
    return any(k in text for k in MEAL_KEYWORDS)


def shared_meals(events: Iterable[MealEvent], tz: ZoneInfo) -> list[SharedMeal]:
    """Events with company at a meal time (or with a meal keyword); skips all-day and declined."""
    meals: list[SharedMeal] = []
    for e in events:
        if e.all_day or e.declined or e.other_attendees < 1:
            continue
        day = e.start.astimezone(tz).date()
        in_window = any(
            e.start < w_end and e.end > w_start
            for w_start, w_end in (_local_window(day, a, b, tz) for a, b in MEAL_WINDOWS)
        )
        if in_window or _has_keyword(e):
            meals.append(SharedMeal(day, e.start, e.end))
    return sorted(meals, key=lambda m: m.start)


def _evening(meal: SharedMeal, tz: ZoneInfo) -> bool:
    return meal.start.astimezone(tz).time() >= time(17, 0)


def dedupe(
    visit_list: Sequence[Visit], meals: Sequence[SharedMeal], tz: ZoneInfo
) -> list[CompanyDay]:
    """Per-day ledger. A meal overlapping a visit counts as part of that evening, not extra."""
    days: dict[date, dict[str, object]] = {}

    def slot(d: date) -> dict[str, object]:
        return days.setdefault(d, {"evening": False, "meals": 0, "minutes": 0, "guests": set()})

    for v in visit_list:
        s = slot(v.day)
        s["evening"] = True
        s["minutes"] = int(s["minutes"]) + v.minutes  # type: ignore[call-overload]
        s["guests"].add(v.guest_hash)  # type: ignore[attr-defined]
    for m in meals:
        overlaps = any(v.day == m.day and m.start < v.end and m.end > v.start for v in visit_list)
        s = slot(m.day)
        if overlaps:
            continue
        s["meals"] = int(s["meals"]) + 1  # type: ignore[call-overload]
        if _evening(m, tz):
            s["evening"] = True
    return [
        CompanyDay(
            d,
            bool(s["evening"]),
            int(s["meals"]),  # type: ignore[call-overload]
            int(s["minutes"]),  # type: ignore[call-overload]
            tuple(sorted(s["guests"])),  # type: ignore[call-overload]
        )
        for d, s in sorted(days.items())
    ]
