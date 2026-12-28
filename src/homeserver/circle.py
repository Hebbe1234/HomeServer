"""Circle: per-person meeting stats from calendar titles. Pure, no I/O.

A person is matched in a title by first name or alias as a whole word, case-insensitively. Names
that are also common words (Bo, Mark, Will ...) only match when capitalised in the title or when
given as an explicit alias. Stats are over distinct days: last seen, median gap, and the ratio of
days since last seen over the median gap (or over a target gap when one is set).
"""

import bisect
import itertools
import re
import statistics
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import holiday_days
from homeserver.event_picker import Slot, free_slots
from homeserver.gaps import incomplete_days, incomplete_note
from homeserver.queries import get_tasks, list_events
from homeserver.rhythms import (
    _LOOKBACK,
    MIN_INTERVAL_DAYS,
    MIN_OCCURRENCES,
    OVERDUE_RATIO,
    _calendar_occurrences,
)
from homeserver.store.repo import Repository

# First names that are ordinary words in Danish or English; need a capital letter to count.
COMMON_WORDS = frozenset(
    {"bo", "mark", "will", "may", "bill", "rose", "grant", "dan", "hope", "joy", "art", "ray",
     "jan", "per", "dag", "ven", "lis", "ida", "kim", "lind", "sky", "ben", "pat", "sue"}
)  # fmt: skip


@dataclass(frozen=True)
class Person:
    name: str  # first name
    aliases: tuple[str, ...] = ()
    target_gap_days: int | None = None


@dataclass(frozen=True)
class PersonStats:
    last_seen: date
    median_gap: float
    ratio: float  # days since last seen / gap
    count: int


def _pattern(words: Iterable[str]) -> re.Pattern[str] | None:
    parts = [re.escape(w.strip()) for w in words if w.strip()]
    if not parts:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE)


def _matches(title: str, person: Person) -> bool:
    first = person.name.strip()
    alias = _pattern(person.aliases)
    if alias and alias.search(title):
        return True
    pattern = _pattern([first])
    if pattern is None:
        return False
    for m in pattern.finditer(title):
        if first.casefold() not in COMMON_WORDS or m.group()[:1].isupper():
            return True
    return False


def person_occurrences(
    events: Iterable[tuple[str, date]], people: Iterable[Person]
) -> dict[str, list[date]]:
    """Per person name, the ascending distinct days on which a title mentions them."""
    roster = list(people)
    days: dict[str, set[date]] = {p.name: set() for p in roster}
    for title, day in events:
        for p in roster:
            if _matches(title, p):
                days[p.name].add(day)
    return {name: sorted(d) for name, d in days.items()}


def person_stats(
    days: Iterable[date], today: date, target_gap_days: int | None = None
) -> PersonStats | None:
    """Stats for a person, or None when under 3 distinct days or (without a target gap) the median
    gap is under 7 days (someone seen weekly is not a rhythm to nudge)."""
    ordered = sorted(set(days))
    if len(ordered) < MIN_OCCURRENCES:
        return None
    median = float(statistics.median((b - a).days for a, b in itertools.pairwise(ordered)))
    gap = float(target_gap_days) if target_gap_days else median
    if not target_gap_days and median <= MIN_INTERVAL_DAYS:
        return None
    last = ordered[-1]
    return PersonStats(last, median, round((today - last).days / gap, 2), len(ordered))


@dataclass(frozen=True)
class CircleEntry:
    name: str
    last_seen: date
    typical_gap_days: float
    ratio: float
    count: int
    target_gap_days: int | None
    person_id: int | None  # circle_person row id when the person has settings, else None
    birthday_id: int | None = None  # the birthday person this is (to give them settings), if any


def build_roster(repo: Repository) -> list[tuple[Person, int | None, int | None]]:
    """People to track with their circle_person id and birthday id: extras and overrides first,
    then the birthday people without settings (first name). Muted people are left out; first name
    wins on clashes."""
    birthdays = {p.id: p for p in repo.list_people()}
    roster: dict[str, tuple[Person, int | None, int | None]] = {}
    overridden: set[int] = set()
    for c in repo.list_circle_people():
        if c.birthday_id is not None:
            overridden.add(c.birthday_id)
        if c.muted:
            continue
        person = Person(c.name, c.aliases, c.target_gap_days)
        roster.setdefault(c.name.casefold(), (person, c.id, c.birthday_id))
    for p in birthdays.values():
        first = p.name.split()[0] if p.name.split() else ""
        if first and p.id not in overridden:
            roster.setdefault(first.casefold(), (Person(first), None, p.id))
    return list(roster.values())


def _shifter(skip: Collection[date]) -> Callable[[date], date]:
    """Map a day to a day number in which the `skip` days (no data, holidays) do not exist."""
    ordered = sorted(skip)
    return lambda d: d - timedelta(days=bisect.bisect_right(ordered, d))


def circle_notes(repo: Repository, settings: Settings, clock: Clock) -> list[str]:
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    skipped = incomplete_days(repo, settings, clock, "gcal", today - _LOOKBACK, today)
    note = incomplete_note("gcal", len(skipped))
    return [note] if note else []


def get_circle(
    repo: Repository, settings: Settings, clock: Clock, min_ratio: float | None = OVERDUE_RATIO
) -> list[CircleEntry]:
    """Tracked people with stats, most overdue first; `min_ratio` None keeps everyone with stats.

    Days without calendar data and public holidays do not count towards gaps (as for rhythms).
    """
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    roster = build_roster(repo)
    if not roster:
        return []
    skip = incomplete_days(repo, settings, clock, "gcal", today - _LOOKBACK, today) | holiday_days(
        repo.session, today - _LOOKBACK, today
    )
    shift = _shifter(skip)
    events = [(t, d) for t, d in _calendar_occurrences(repo, tz) if d <= today]
    occurrences = person_occurrences(events, [p for p, _, _ in roster])
    found = []
    for person, pid, bid in roster:
        days = [shift(d) for d in occurrences[person.name] if d not in skip]
        stats = person_stats(days, shift(today), person.target_gap_days)
        if stats is None:
            continue
        # last_seen is in shifted day numbers; report the real last day.
        real_last = max(d for d in occurrences[person.name] if d not in skip)
        if min_ratio is not None and stats.ratio <= min_ratio:
            continue
        found.append(
            CircleEntry(
                person.name,
                real_last,
                stats.median_gap,
                stats.ratio,
                stats.count,
                person.target_gap_days,
                pid,
                bid,
            )
        )
    found.sort(key=lambda e: (-e.ratio, e.name))
    return found


REVIEW_TOP = 3
SLOTS_PER_PERSON = 2
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class CircleRow:
    """One overdue person as shown in the weekly review: whole weeks and ready-made phrasing."""

    name: str
    weeks_since: int
    typical_gap_weeks: int
    ratio: float
    free_slots: list[str]
    line: str


def weeks_label(days: float) -> int:
    """Whole weeks for a span in days, at least 1."""
    return max(1, round(days / 7))


def slot_label(slot: Slot) -> str:
    """ "Thursday evening", "Saturday lunch" (weekend slot starting before 14:00) or "Sunday
    afternoon"."""
    day = _DAYS[slot.start.weekday()]
    if slot.start.weekday() < 5:
        return f"{day} evening"
    return f"{day} lunch" if slot.start.hour < 14 else f"{day} afternoon"


def circle_line(entry: CircleEntry, free_slots: list[str], today: date) -> str:
    """ "Mette: 9 weeks, you usually meet every 5. You are free Thursday evening and Saturday
    lunch"; the slot part is left out without slots. Never asks to contact anyone."""
    since = weeks_label((today - entry.last_seen).days)
    line = (
        f"{entry.name}: {since} weeks, you usually meet every {weeks_label(entry.typical_gap_days)}"
    )
    if free_slots:
        line += f". You are free {' and '.join(free_slots)}"
    return line


def assign_slots(entries: list[CircleEntry], slots: list[Slot]) -> list[list[str]]:
    """Up to two free slots per person, earliest first and on different days, each slot given to
    one person only."""
    pool = sorted(slots, key=lambda s: s.start)
    result: list[list[str]] = []
    for _ in entries:
        chosen: list[Slot] = []
        for s in pool:
            if len(chosen) == SLOTS_PER_PERSON:
                break
            if all(s.start.date() != c.start.date() for c in chosen):
                chosen.append(s)
        pool = [s for s in pool if s not in chosen]
        result.append([slot_label(s) for s in chosen])
    return result


def review_rows(
    entries: list[CircleEntry],
    slots: list[Slot],
    today: date,
    top: int = REVIEW_TOP,
) -> list[CircleRow]:
    """The `top` most overdue people with free-slot suggestions."""
    shown = entries[:top]
    return [
        CircleRow(
            e.name,
            weeks_label((today - e.last_seen).days),
            weeks_label(e.typical_gap_days),
            e.ratio,
            labels,
            circle_line(e, labels, today),
        )
        for e, labels in zip(shown, assign_slots(shown, slots), strict=True)
    ]


def week_slots(repo: Repository, settings: Settings, clock: Clock) -> list[Slot]:
    """Free evenings and weekend afternoons of the next 7 days (empty without a calendar)."""
    cal = list_events(repo, settings, clock)
    if cal is None:
        return []
    tasks = get_tasks(repo, settings, clock)
    return free_slots(
        cal.events,
        tasks.tasks if tasks is not None else (),
        clock.now(),
        tz=ZoneInfo(settings.timezone),
    )
