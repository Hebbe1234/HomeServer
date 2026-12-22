"""Pure lump detector and six-month projection for lumpy months (#1618).

Takes YNAB transactions (in memory) and finds large, irregular outflows (insurance, car tax),
then projects the ones that repeat yearly into the coming months. Deleted rows, transfers,
inflows, uncategorised rows and the ignored YNAB groups are skipped. A category with a charge in
10+ of the last 12 months is regular spending (rent, groceries) and never counts as a lump.
Nothing here touches the database.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from homeserver.sources.ynab.client import Transaction, TransactionSplit

# Category names YNAB books under the groups the budget view ignores.
IGNORED_CATEGORIES = {"internal master category", "credit card payments"}
REGULAR_MONTHS = 10
MIN_HISTORY_MONTHS = 14
YEARLY_DAYS = 20
YEARLY_AMOUNT = 0.25


@dataclass(frozen=True)
class Lump:
    date: date
    amount: float  # positive
    category: str
    yearly: bool  # has a match about 12 months earlier or later


class Lumps(list[Lump]):
    """The detected lumps plus the date of the oldest stored transaction."""

    oldest: date | None = None


@dataclass(frozen=True)
class MonthProjection:
    month: str  # YYYY-MM
    low: float
    high: float
    expected: float
    top_categories: list[str]


@dataclass(frozen=True)
class Projection:
    insufficient_history: bool
    months: list[MonthProjection] = field(default_factory=list)
    set_aside_per_month: float = 0.0


def _add_months(d: date, n: int) -> date:
    idx = d.year * 12 + d.month - 1 + n
    year, month = divmod(idx, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def _outflows(transactions: list[Transaction]) -> list[tuple[date, float, str]]:
    rows: list[tuple[date, float, str]] = []
    for t in transactions:
        if t.deleted or t.transfer:
            continue
        parts = (
            [(s.amount, s.category_name) for s in t.splits]
            if t.splits
            else [(t.amount, t.category_name)]
        )
        for amount, category in parts:
            name = (category or "").strip()
            if amount >= 0 or not name or name.casefold() in IGNORED_CATEGORIES:
                continue
            rows.append((date.fromisoformat(t.date), -amount, name))
    return rows


def _matches(a: Lump | tuple[date, float], b: tuple[date, float]) -> bool:
    ad, aa = (a.date, a.amount) if isinstance(a, Lump) else a
    gap = abs((ad - _add_months(b[0], 12)).days)
    return gap <= YEARLY_DAYS and abs(aa - b[1]) <= YEARLY_AMOUNT * max(aa, b[1])


def detect(transactions: list[Transaction], today: date, min_amount: float) -> Lumps:
    """Large irregular outflows in the stored history, oldest first."""
    rows = _outflows(transactions)
    start = _month_index(today) - 11
    active: dict[str, set[int]] = {}
    for d, _, cat in rows:
        if start <= _month_index(d) <= _month_index(today):
            active.setdefault(cat, set()).add(_month_index(d))
    big = [
        (d, a, c) for d, a, c in rows if a >= min_amount and len(active.get(c, ())) < REGULAR_MONTHS
    ]
    lumps = Lumps()
    lumps.oldest = oldest_date(transactions)
    for d, a, c in big:
        same = [(d2, a2) for d2, a2, c2 in big if c2 == c and (d2, a2) != (d, a)]
        yearly = any(_matches(x, (d, a)) or _matches((d, a), x) for x in same)
        lumps.append(Lump(d, a, c, yearly))
    lumps.sort(key=lambda lump: (lump.date, lump.category))
    return lumps


def oldest_date(transactions: list[Transaction]) -> date | None:
    dates = [date.fromisoformat(t.date) for t in transactions if not t.deleted]
    return min(dates) if dates else None


def project(
    lumps: list[Lump],
    today: date,
    months: int = 6,
) -> Projection:
    """Expected lumps per coming month (after today's month) and the monthly set-aside."""
    oldest = lumps.oldest if isinstance(lumps, Lumps) else None
    if oldest is None or _add_months(oldest, MIN_HISTORY_MONTHS) > today:
        return Projection(insufficient_history=True)
    out: list[MonthProjection] = []
    best_expected, best_index = 0.0, 0
    for i in range(1, months + 1):
        target = _add_months(today.replace(day=1), i)
        source = _month_index(target) - 12
        sure: dict[str, float] = {}
        maybe: dict[str, float] = {}
        for lump in lumps:
            if _month_index(lump.date) != source:
                continue
            bucket = sure if lump.yearly else maybe
            bucket[lump.category] = bucket.get(lump.category, 0.0) + lump.amount
        expected = sum(sure.values())
        top = sorted(sure, key=lambda c: (-sure[c], c))[:2]
        out.append(
            MonthProjection(
                month=f"{target.year}-{target.month:02d}",
                low=expected * (1 - YEARLY_AMOUNT),
                high=expected * (1 + YEARLY_AMOUNT) + sum(maybe.values()),
                expected=expected,
                top_categories=top,
            )
        )
        if expected > best_expected:
            best_expected, best_index = expected, i
    return Projection(False, out, best_expected / best_index if best_index else 0.0)


def transactions_from_payloads(payloads: list[dict[str, Any]]) -> list[Transaction]:
    """Rebuild transactions from stored `ynab/transaction` payloads (no payee, no memo)."""
    rows: list[Transaction] = []
    for p in payloads:
        try:
            date.fromisoformat(str(p["date"])[:10])
            splits = [
                TransactionSplit(float(s["amount"]), s.get("category_id"), s.get("category_name"))
                for s in p.get("splits") or []
            ]
            rows.append(
                Transaction(
                    id=str(p.get("id", "")),
                    date=str(p["date"])[:10],
                    amount=float(p["amount"]),
                    category_id=p.get("category_id"),
                    category_name=p.get("category_name"),
                    deleted=bool(p.get("deleted")),
                    splits=splits,
                )
            )
        except (KeyError, ValueError, TypeError):
            continue
    return rows


@dataclass(frozen=True)
class LumpCategory:
    category: str
    expected: float
    evidence_dates: list[date]
    yearly: bool  # confirmed by a match a year apart; otherwise only a possible repeat


@dataclass(frozen=True)
class LumpMonth:
    month: str
    low: float
    high: float
    expected: float
    categories: list[LumpCategory]


@dataclass(frozen=True)
class LumpsResult:
    state: str  # ok | insufficient_history | no_data
    reason: str | None
    months: list[LumpMonth]
    set_aside_per_month: float
    summary: str


def _summary(months: list[LumpMonth], set_aside: float) -> str:
    peak = max(months, key=lambda m: m.expected, default=None)
    if peak is None or peak.expected <= 0:
        return "No lumpy months expected in the next six months."
    names = ", ".join(c.category for c in peak.categories if c.yearly)
    return (
        f"{peak.month} looks lumpy: about {peak.expected:,.0f} kr expected ({names}). "
        f"Setting aside about {set_aside:,.0f} kr a month covers it."
    )


def build_result(lumps: Lumps, today: date, months: int = 6) -> LumpsResult:
    """The projection with per-category detail and a plain summary line."""
    proj = project(lumps, today, months)
    if proj.insufficient_history:
        return LumpsResult(
            "insufficient_history",
            "Less than 14 months of budget history, too short to see yearly repeats.",
            [],
            0.0,
            "Not enough history yet to spot lumpy months.",
        )
    out: list[LumpMonth] = []
    for mp in proj.months:
        year, mon = (int(x) for x in mp.month.split("-"))
        source = year * 12 + mon - 1 - 12
        cats: dict[tuple[str, bool], list[Lump]] = {}
        for lump in lumps:
            if _month_index(lump.date) == source:
                cats.setdefault((lump.category, lump.yearly), []).append(lump)
        detail = [
            LumpCategory(c, sum(x.amount for x in ls), [x.date for x in ls], yearly)
            for (c, yearly), ls in cats.items()
        ]
        detail.sort(key=lambda d: (not d.yearly, -d.expected, d.category))
        out.append(LumpMonth(mp.month, mp.low, mp.high, mp.expected, detail))
    return LumpsResult(
        "ok", None, out, proj.set_aside_per_month, _summary(out, proj.set_aside_per_month)
    )


LUMPY_FACTOR = 1.5
_DA_MONTHS = [
    "januar", "februar", "marts", "april", "maj", "juni",
    "juli", "august", "september", "oktober", "november", "december",
]  # fmt: skip


def _kr(n: float) -> str:
    return f"{n:,.0f}".replace(",", " ")


def review_line(result: LumpsResult) -> str | None:
    """One Danish line on the lumpiest coming month; None unless it is 1.5x the median month."""
    if result.state != "ok" or not result.months:
        return None
    expected = sorted(m.expected for m in result.months)
    mid = len(expected) // 2
    median = expected[mid] if len(expected) % 2 else (expected[mid - 1] + expected[mid]) / 2
    peak = max(result.months, key=lambda m: m.expected)
    if peak.expected <= 0 or peak.expected < LUMPY_FACTOR * median:
        return None
    names = ", ".join(c.category for c in peak.categories if c.yearly)
    month = _DA_MONTHS[int(peak.month[5:7]) - 1]
    return (
        f"Næste store udgiftsmåned: {month} ca. {_kr(peak.expected)} kr ({names}); "
        f"læg ca. {_kr(result.set_aside_per_month)} kr/md til side"
    )
