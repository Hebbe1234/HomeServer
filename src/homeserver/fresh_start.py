"""Fresh start: offer to restart something that lapsed at a natural landmark (a new week, month
or year, a birthday, the first workday after a break), at a smaller size.

Pure functions, no I/O: callers load goals, rhythms, birthdays and day kinds and pass them in.
At most one offer is returned, and not more than one landmark per week.
"""

import calendar
import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from homeserver.core.config import Settings
from homeserver.daykind import DayKind, DayKindEntry
from homeserver.rhythms import Rhythm

RHYTHM_LAPSE_RATIO = 1.5
HORIZON_DAYS = 7
MIN_BREAK_DAYS = 3  # consecutive non-workdays that make the next workday a fresh start

LandmarkKind = Literal["year", "birthday", "month", "break", "week"]
_PRIORITY: dict[str, int] = {"year": 0, "birthday": 1, "month": 2, "break": 3, "week": 4}


@dataclass(frozen=True)
class GoalActivity:
    name: str
    target: float
    progress: float
    start: date
    end: date
    last_progress: date | None  # date of the latest entry, None when there is none


@dataclass(frozen=True)
class LapsedItem:
    kind: Literal["goal", "rhythm"]
    name: str
    days: int  # days without progress / since last done
    severity: float  # 1.0 = exactly at the lapse threshold
    restart_target: float  # goal: amount to aim for; rhythm: days until the next one


@dataclass(frozen=True)
class Landmark:
    kind: LandmarkKind
    day: date
    label: str


@dataclass(frozen=True)
class Offer:
    item: LapsedItem
    landmark: Landmark
    visible: bool  # card shows on the landmark day and the day after


def lapsed_items(
    goals: list[GoalActivity], rhythms: list[Rhythm], today: date, settings: Settings
) -> list[LapsedItem]:
    """Lapsed goals and rhythms, most lapsed first."""
    lapse = settings.fresh_start_goal_lapse_days
    factor = settings.fresh_start_restart_factor
    items: list[LapsedItem] = []
    for g in goals:
        remaining = g.target - g.progress
        if remaining <= 0 or not g.start <= today <= g.end:
            continue
        days = (today - (g.last_progress or g.start)).days
        if days >= lapse:
            items.append(
                LapsedItem("goal", g.name, days, days / lapse, round(remaining * factor, 1))
            )
    for r in rhythms:
        if r.overdue_ratio > RHYTHM_LAPSE_RATIO:
            items.append(
                LapsedItem(
                    "rhythm",
                    r.title,
                    (today - r.last_seen).days,
                    r.overdue_ratio / RHYTHM_LAPSE_RATIO,
                    float(math.ceil(r.typical_days * factor)),
                )
            )
    items.sort(key=lambda i: (-i.severity, i.name))
    return items


def landmarks(
    today: date,
    birthdays: list[tuple[str, date]],
    day_kinds: list[DayKindEntry],
    horizon_days: int = HORIZON_DAYS,
) -> list[Landmark]:
    """Landmarks from yesterday to `horizon_days` ahead, nearest first.

    `birthdays` are (name, date) pairs, any year. `day_kinds` should cover the same range plus
    the days before it, so a break that started earlier is seen.
    """
    start = today - timedelta(days=1)
    end = today + timedelta(days=horizon_days)
    found: list[Landmark] = []
    for offset in range((end - start).days + 1):
        d = start + timedelta(days=offset)
        if d.month == 1 and d.day == 1:
            found.append(Landmark("year", d, "The new year is a clean page"))
        elif d.day == 1:
            found.append(Landmark("month", d, f"{calendar.month_name[d.month]} is a clean page"))
        if d.weekday() == 0:
            found.append(Landmark("week", d, "Monday is a clean page"))
        for name, born in birthdays:
            if (born.month, born.day) == (d.month, d.day):
                found.append(Landmark("birthday", d, f"{name}'s birthday is a clean page"))
    kinds = {e.day: e.kind for e in day_kinds}
    for d in sorted(kinds):
        if not start <= d <= end or kinds[d] != DayKind.WORKDAY:
            continue
        run = 0
        while kinds.get(d - timedelta(days=run + 1), DayKind.WORKDAY) != DayKind.WORKDAY:
            run += 1
        if run >= MIN_BREAK_DAYS:
            found.append(Landmark("break", d, "Back from the break is a clean page"))
    found.sort(key=lambda m: (abs((m.day - today).days), _PRIORITY[m.kind]))
    return found


def pick_offer(
    goals: list[GoalActivity],
    rhythms: list[Rhythm],
    today: date,
    birthdays: list[tuple[str, date]],
    day_kinds: list[DayKindEntry],
    settings: Settings,
    last_offered: date | None = None,
    horizon_days: int = HORIZON_DAYS,
) -> Offer | None:
    """The one fresh-start offer for today, or None.

    The nearest landmark within `horizon_days` is used. `last_offered` is the landmark day of the
    previous offer: a different landmark less than a week from it is skipped (one offer a week),
    while the same landmark keeps showing. `visible` is true on the landmark day and the day after.
    """
    items = lapsed_items(goals, rhythms, today, settings)
    if not items:
        return None
    for m in landmarks(today, birthdays, day_kinds, horizon_days):
        if (
            last_offered is not None
            and m.day != last_offered
            and abs((m.day - last_offered).days) < 7
        ):
            continue
        return Offer(items[0], m, 0 <= (today - m.day).days <= 1)
    return None
