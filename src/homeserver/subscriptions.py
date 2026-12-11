"""Pure recurring-charge detector for the Subscription pulse (#1293).

Takes YNAB transactions (in memory, with payee) and finds charges that repeat at a steady
cadence from the same payee: monthly (27-34 days apart, at least 3 charges) or yearly (360-370
days, at least 2). Inflows, transfers, deleted rows and rows without a payee are ignored.

Price changes: a charge that differs from the previous one by more than 2 percent and 1 kr
starts a new price level. Within a level, charges stay within 10 percent of the level's median.
Every level except the newest must hold at least two charges, so wildly varying amounts
(electricity, shopping) are not mistaken for a subscription with constant price changes.
Nothing here touches the database; the payee must never be stored for non-recurring rows.
"""

import calendar
import itertools
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Literal

from homeserver.sources.ynab.client import Transaction

Cadence = Literal["monthly", "yearly"]

# (min days, max days, min charges)
_WINDOWS: dict[Cadence, tuple[int, int, int]] = {
    "monthly": (27, 34, 3),
    "yearly": (360, 370, 2),
}
LEVEL_BAND = 0.10
CHANGE_RATIO = 0.02
CHANGE_MIN_KR = 1.0
MAX_LEVEL_JUMP = 2.0  # a new price level may be at most 2x (or 1/2x) the previous
LAPSE_GRACE_DAYS = 10  # past the latest expected date before a subscription counts as ended


@dataclass(frozen=True)
class PricePoint:
    since: date  # first charge at this price
    amount: float
    previous: float | None  # the price before, None for the first one


@dataclass(frozen=True)
class Subscription:
    payee: str
    cadence: Cadence
    amount: float  # current typical price in kr (positive)
    last_charge: date
    next_charge: date
    price_history: list[PricePoint]


def detect_subscriptions(transactions: list[Transaction], today: date) -> list[Subscription]:
    """Subscriptions that are still running, soonest next charge first."""
    groups: dict[str, list[tuple[date, float]]] = {}
    names: dict[str, str] = {}
    for t in transactions:
        payee = (t.payee_name or "").strip()
        if t.deleted or t.transfer or t.amount >= 0 or not payee:
            continue
        key = payee.casefold()
        names.setdefault(key, payee)
        groups.setdefault(key, []).append((date.fromisoformat(t.date), -t.amount))
    found = [
        sub
        for key, rows in groups.items()
        if (sub := _detect(names[key], sorted(rows), today)) is not None
    ]
    return sorted(found, key=lambda s: (s.next_charge, s.payee.casefold()))


def _detect(payee: str, rows: list[tuple[date, float]], today: date) -> Subscription | None:
    for cadence, (low, high, minimum) in _WINDOWS.items():
        chain = _trailing_chain(rows, low, high)
        if len(chain) < minimum:
            continue
        levels = _levels(chain)
        if levels is None:
            continue
        next_charge = _next_charge(chain, cadence)
        if next_charge + timedelta(days=high - low + LAPSE_GRACE_DAYS) < today:
            return None
        history: list[PricePoint] = []
        previous: float | None = None
        for level in levels:
            price = round(median(a for _, a in level), 2)
            history.append(PricePoint(level[0][0], price, previous))
            previous = price
        return Subscription(payee, cadence, history[-1].amount, chain[-1][0], next_charge, history)
    return None


def _trailing_chain(
    rows: list[tuple[date, float]], low: int, high: int
) -> list[tuple[date, float]]:
    """The newest run of charges whose gaps all fit the cadence window."""
    chain = [rows[-1]]
    for row in reversed(rows[:-1]):
        gap = (chain[0][0] - row[0]).days
        if not low <= gap <= high:
            break
        chain.insert(0, row)
    return chain


def _levels(chain: list[tuple[date, float]]) -> list[list[tuple[date, float]]] | None:
    levels: list[list[tuple[date, float]]] = [[chain[0]]]
    for prev, cur in itertools.pairwise(chain):
        diff = abs(cur[1] - prev[1])
        if diff > CHANGE_RATIO * prev[1] and diff > CHANGE_MIN_KR:
            levels.append([cur])
        else:
            levels[-1].append(cur)
    for i, level in enumerate(levels):
        mid = median(a for _, a in level)
        if any(abs(a - mid) > LEVEL_BAND * mid for _, a in level):
            return None
        if i < len(levels) - 1 and len(level) < 2:
            return None
        if i > 0:
            ratio = mid / median(a for _, a in levels[i - 1])
            if not 1 / MAX_LEVEL_JUMP <= ratio <= MAX_LEVEL_JUMP:
                return None
    return levels


def _next_charge(chain: list[tuple[date, float]], cadence: Cadence) -> date:
    last = chain[-1][0]
    if cadence == "yearly":
        year = last.year + 1
        return date(year, last.month, min(last.day, calendar.monthrange(year, last.month)[1]))
    # Typical day of month, clamped: a charge on the 31st lands on the 30th in short months.
    day = int(median(d.day for d, _ in chain))
    year, month = (last.year + 1, 1) if last.month == 12 else (last.year, last.month + 1)
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))
