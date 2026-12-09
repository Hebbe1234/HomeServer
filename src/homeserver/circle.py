"""Circle: per-person meeting stats from calendar titles. Pure, no I/O.

A person is matched in a title by first name or alias as a whole word, case-insensitively. Names
that are also common words (Bo, Mark, Will ...) only match when capitalised in the title or when
given as an explicit alias. Stats are over distinct days: last seen, median gap, and the ratio of
days since last seen over the median gap (or over a target gap when one is set).
"""

import itertools
import re
import statistics
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from homeserver.rhythms import MIN_INTERVAL_DAYS, MIN_OCCURRENCES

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
