"""Sealed evening: once a month one event is picked for an evening and kept secret until shortly
before it starts.

Pure logic, no I/O. `free_evenings` keeps the evenings with nothing in the calendar and no early
start the next morning; `pick` ranks the events that start in them with the quest ranking and
returns the best plus two alternatives.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from homeserver.queries import TasteProfile
from homeserver.quest import (
    DEFAULT_TZ,
    EVENING,
    QUEST_KINDS,
    PastQuest,
    Quest,
    Slot,
    parse_iso,
    rank_quests,
)
from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.seen import normalize_title

REVEAL_LEAD = timedelta(hours=2)
HEAVY_MORNING = time(10)  # a timed calendar item before this the next day makes the night heavy
ALTERNATIVES = 2
WINDOW_DAYS = 28


class _CalendarEvent(Protocol):
    @property
    def start(self) -> str: ...

    @property
    def end(self) -> str: ...

    @property
    def all_day(self) -> bool: ...


@dataclass(frozen=True)
class SealedPick:
    pick: Quest
    alternatives: tuple[Quest, ...]
    evening: date
    reveal_at: datetime


def _on_day(ev: _CalendarEvent, day: date, tz: ZoneInfo) -> bool:
    if ev.all_day:
        return date.fromisoformat(ev.start[:10]) <= day < date.fromisoformat(ev.end[:10])
    return parse_iso(ev.start, tz).astimezone(tz).date() == day


def free_evenings(
    calendar: Sequence[_CalendarEvent],
    today: date,
    days: int = WINDOW_DAYS,
    tz: ZoneInfo = DEFAULT_TZ,
) -> list[Slot]:
    """Evening windows (18-22) over the next `days` days with no calendar item that day and no
    timed item before `HEAVY_MORNING` the next morning."""
    out: list[Slot] = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        if any(_covers(ev, day, tz) for ev in calendar):
            continue
        nxt = day + timedelta(days=1)
        early = datetime.combine(nxt, HEAVY_MORNING, tz)
        if any(
            not ev.all_day and _on_day(ev, nxt, tz) and parse_iso(ev.start, tz) < early
            for ev in calendar
        ):
            continue
        out.append(
            Slot(datetime.combine(day, EVENING[0], tz), datetime.combine(day, EVENING[1], tz))
        )
    return out


def _covers(ev: _CalendarEvent, day: date, tz: ZoneInfo) -> bool:
    """An all-day item on `day`, or a timed one overlapping its evening."""
    if ev.all_day:
        return _on_day(ev, day, tz)
    start, end = datetime.combine(day, EVENING[0], tz), datetime.combine(day, EVENING[1], tz)
    return parse_iso(ev.start, tz) < end and parse_iso(ev.end, tz) > start


RATING_STEP = 1.0  # a 3 adds this to the event kind's score, a 1 subtracts it
KIND_BONUS_CAP = 2.0


def kind_bonus(rated: Iterable[tuple[str, int, bool]]) -> dict[str, float]:
    """Taste weight per event kind from rated evenings: (kind, rating 1-3, swapped).

    A 3 raises the kind, a 1 lowers it, a 2 is neutral. Evenings the owner swapped to are skipped
    (the choice was theirs, not the picker's); vetoed evenings carry no rating at all.
    """
    totals: dict[str, float] = {}
    for kind, rating, swapped in rated:
        if swapped:
            continue
        totals[kind] = totals.get(kind, 0.0) + (rating - 2) * RATING_STEP
    return {k: max(-KIND_BONUS_CAP, min(KIND_BONUS_CAP, v)) for k, v in totals.items() if v != 0.0}


def pick(
    candidates: Iterable[Event],
    free: Sequence[Slot],
    today: date,
    taste: TasteProfile | None = None,
    history: Sequence[PastQuest] = (),
    kinds: Sequence[str] = QUEST_KINDS,
    tz: ZoneInfo = DEFAULT_TZ,
    done_titles: Iterable[str] = (),
    kind_bonus: Mapping[str, float] | None = None,
) -> SealedPick | None:
    """The best event starting in a free evening plus two alternatives (distinct titles), or None.

    `reveal_at` is two hours before the pick starts. Evenings before `today` are ignored.
    """
    slots = [s for s in free if s.start.astimezone(tz).date() >= today]
    ranked = rank_quests(slots, candidates, taste, {}, history, kinds, tz, done_titles, kind_bonus)
    if not ranked:
        return None
    best = ranked[0]
    seen = {normalize_title(best.event.title)}
    alternatives: list[Quest] = []
    for q in ranked[1:]:
        title = normalize_title(q.event.title)
        if title in seen:
            continue
        seen.add(title)
        alternatives.append(q)
        if len(alternatives) == ALTERNATIVES:
            break
    return SealedPick(
        best,
        tuple(alternatives),
        best.event.start.astimezone(tz).date(),
        best.event.start - REVEAL_LEAD,
    )
