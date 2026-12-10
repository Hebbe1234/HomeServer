"""Price tags: what an event of the same kind usually cost, from YNAB discretionary spending.

`price_tag` is a pure function. For every earlier occurrence of the same kind of event (same
`dossier.normalise_title`) it sums the discretionary spend on the event day and the day after,
and returns the median, the range and the sample size; under three samples it stays silent.
Only date, amount and category of the stored `transaction` records are ever used.
"""

import statistics
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.dossier import EventLike, _instant, normalise_title

MIN_SAMPLES = 3
DEFAULT_CATEGORIES = "Eating out,Fun,Entertainment,Restaurants,Hobbies"


@dataclass(frozen=True)
class Spend:
    day: date
    amount: float  # YNAB sign: negative is money out
    category: str | None


@dataclass(frozen=True)
class PriceTag:
    median: float
    low: float
    high: float
    samples: int


def parse_categories(raw: str) -> frozenset[str]:
    """Comma list of category names, trimmed and case-insensitive."""
    return frozenset(p.strip().casefold() for p in raw.split(",") if p.strip())


def spend_rows(payloads: Iterable[Mapping[str, Any]]) -> list[Spend]:
    """Flatten stored `transaction` payloads: deleted rows dropped, splits use their own parts."""
    rows: list[Spend] = []
    for p in payloads:
        if p.get("deleted"):
            continue
        try:
            day = date.fromisoformat(str(p["date"])[:10])
        except (KeyError, ValueError):
            continue
        parts = p.get("splits") or [p]
        for part in parts:
            amount = part.get("amount")
            if isinstance(amount, int | float) and not isinstance(amount, bool):
                name = part.get("category_name")
                rows.append(Spend(day, float(amount), name if isinstance(name, str) else None))
    return rows


def price_tag(
    title: str,
    history: Sequence[EventLike],
    transactions: Sequence[Spend],
    categories: Collection[str],
    today: date,
    *,
    tz: ZoneInfo | None = None,
    event_id: str | None = None,
) -> PriceTag | None:
    key = normalise_title(title)
    if not key:
        return None
    zone = tz or ZoneInfo("UTC")
    wanted = {c.casefold() for c in categories}
    per_day: dict[date, float] = {}
    for t in transactions:
        if t.category is not None and t.category.casefold() in wanted:
            per_day[t.day] = per_day.get(t.day, 0.0) - t.amount
    days: set[date] = set()
    seen: set[str] = set()
    for h in history:
        if h.id == event_id or h.id in seen or normalise_title(h.summary) != key:
            continue
        try:
            day = _instant(h.start, h.all_day, zone).astimezone(zone).date()
        except ValueError:
            continue
        if day >= today:
            continue
        seen.add(h.id)
        days.add(day)
    totals = [
        round(per_day.get(d, 0.0) + per_day.get(d + timedelta(days=1), 0.0), 2)
        for d in sorted(days)
    ]
    totals = [t for t in totals if t > 0]
    if len(totals) < MIN_SAMPLES:
        return None
    return PriceTag(round(statistics.median(totals), 2), min(totals), max(totals), len(totals))
