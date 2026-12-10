"""Worth it?: pick one past purchase to ask about, from the stored YNAB `transaction` records.

`next_worth_it_card` is a pure rule: an outflow at or above the threshold, in an included
category, at least `delay_days` old and not yet answered; oldest first, and at most one card per
ISO week (a verdict given this week withholds the next card until Monday). Only transaction id,
date, amount and category are used; no payee exists in the stored data.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

VERDICTS = ("yes", "meh", "no")
MIRROR_MIN_VERDICTS = 5  # the monthly mirror stays silent below this many answers


@dataclass(frozen=True)
class Purchase:
    id: str
    day: date
    amount: float  # YNAB sign: negative is money out
    category: str | None


@dataclass(frozen=True)
class WorthItCard:
    transaction_id: str
    day: date
    amount: float  # kroner spent, positive
    category: str
    days_ago: int


def validate_verdict(verdict: str) -> str:
    if verdict not in VERDICTS:
        raise ValueError("verdict must be yes, meh or no")
    return verdict


def _number(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return None


def parse_purchases(payloads: Iterable[Mapping[str, Any]]) -> list[Purchase]:
    """Flatten stored `transaction` payloads: deleted and malformed rows dropped.

    A split transaction becomes one purchase per category (its parts in that category summed),
    so the card can name a category; the id stays the transaction id.
    """
    rows: list[Purchase] = []
    for p in payloads:
        tid = p.get("id")
        if p.get("deleted") or not isinstance(tid, str):
            continue
        try:
            day = date.fromisoformat(str(p["date"])[:10])
        except (KeyError, ValueError):
            continue
        parts = p.get("splits") or [p]
        per_category: dict[str | None, float] = {}
        for part in parts:
            amount = _number(part.get("amount"))
            if amount is None:
                continue
            name = part.get("category_name")
            key = name if isinstance(name, str) else None
            per_category[key] = per_category.get(key, 0.0) + amount
        rows.extend(Purchase(tid, day, round(a, 2), c) for c, a in per_category.items())
    return rows


def next_worth_it_card(
    purchases: Iterable[Purchase],
    answered: Mapping[str, datetime],
    today: date,
    *,
    min_amount: int,
    categories: Collection[str],
    delay_days: int,
) -> WorthItCard | None:
    """The purchase to ask about now, or None. `answered` maps transaction id to answer time."""
    if any(at.date().isocalendar()[:2] == today.isocalendar()[:2] for at in answered.values()):
        return None
    wanted = {c.casefold() for c in categories}
    best: Purchase | None = None
    for p in purchases:
        if (
            p.id in answered
            or p.category is None
            or p.category.casefold() not in wanted
            or -p.amount < min_amount
            or (today - p.day).days < delay_days
        ):
            continue
        if best is None or (p.day, p.id) < (best.day, best.id):
            best = p
    if best is None or best.category is None:
        return None
    return WorthItCard(best.id, best.day, -best.amount, best.category, (today - best.day).days)


@dataclass(frozen=True)
class CategoryTally:
    category: str
    yes: int
    meh: int
    no: int

    @property
    def total(self) -> int:
        return self.yes + self.meh + self.no


def category_tallies(
    verdicts: Mapping[str, str], purchases: Iterable[Purchase]
) -> list[CategoryTally]:
    """Yes / meh / no counts per category, most answered first (ties by name).

    A split purchase counts under the category it spent most in. Verdicts whose transaction is
    gone or has no category are left out.
    """
    main: dict[str, tuple[float, str]] = {}  # transaction id -> (amount, category)
    for p in purchases:
        if p.category is None or p.id not in verdicts:
            continue
        if p.id not in main or p.amount < main[p.id][0]:
            main[p.id] = (p.amount, p.category)
    counts: dict[str, dict[str, int]] = {}
    for tid, (_, category) in main.items():
        counts.setdefault(category, dict.fromkeys(VERDICTS, 0))[verdicts[tid]] += 1
    rows = [CategoryTally(c, n["yes"], n["meh"], n["no"]) for c, n in counts.items()]
    return sorted(rows, key=lambda t: (-t.total, t.category))


def mirror_lines(verdicts: Mapping[str, str], purchases: Iterable[Purchase]) -> list[str]:
    """One line per category ("Electronics: 1 of 4 worth it"); empty under 5 answered verdicts."""
    tallies = category_tallies(verdicts, purchases)
    if sum(t.total for t in tallies) < MIRROR_MIN_VERDICTS:
        return []
    return [f"{t.category}: {t.yes} of {t.total} worth it" for t in tallies]
