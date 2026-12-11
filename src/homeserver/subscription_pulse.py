"""Subscription pulse: stored subscription records joined with what the hub can see being used.

Facts only, never advice. Payee names appear here and in the subscription records, nowhere in
the generic budget output. `last_used` comes from sources we observe (Jellyfin, Letterboxd,
Instapaper, the library); a service we cannot observe is `unknown`, never guessed.
"""

from dataclasses import dataclass
from datetime import date, datetime

from homeserver.sources.base import Record

UNUSED_DAYS = 60
PRICE_CHANGE_DAYS = 45  # a price change counts as new for this long
UNKNOWN = "unknown"

# Lower-case payee fragment -> the observed source that shows the service in use.
SUBSCRIPTION_USAGE_MAP: dict[str, str] = {
    "jellyfin": "jellyfin",
    "letterboxd": "letterboxd",
    "instapaper": "instapaper",
    "bibliotek": "library",
    "library": "library",
}


@dataclass(frozen=True)
class SubscriptionView:
    payee: str
    cadence: str
    amount: float
    monthly_amount: float
    next_charge: date
    price_changed: bool
    previous_amount: float | None
    last_used: str  # ISO date or "unknown"
    unused_days: int | None  # only when last_used is known and at least UNUSED_DAYS ago
    not_used_in_60_days: bool


@dataclass(frozen=True)
class SubscriptionsResult:
    items: list[SubscriptionView]
    monthly_total: float
    line: str | None
    as_of: datetime | None
    stale: bool


def usage_source(payee: str) -> str | None:
    folded = payee.casefold()
    return next((src for key, src in SUBSCRIPTION_USAGE_MAP.items() if key in folded), None)


def last_used_dates(
    jellyfin: list[Record],
    letterboxd: list[Record],
    instapaper: list[Record],
    library: list[Record],
) -> dict[str, date]:
    """Newest sign of use per observed source."""
    out: dict[str, date] = {}

    def note(source: str, day: date | None) -> None:
        if day is not None and (source not in out or day > out[source]):
            out[source] = day

    for r in jellyfin:
        note("jellyfin", _parse(r.payload.get("last_played")))
    for r in letterboxd:
        note("letterboxd", r.observed_at.date())
    for r in instapaper:
        note("instapaper", _parse(r.payload.get("saved_at")))
    for r in library:
        for loan in r.payload.get("loans") or []:
            note("library", _parse(loan.get("loan_date")))
    return out


def _parse(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None


def build_view(payload: dict[str, object], today: date, used: dict[str, date]) -> SubscriptionView:
    cadence = str(payload["cadence"])
    amount = float(str(payload["amount"]))
    history = payload.get("price_history") or []
    changed, previous = False, None
    if isinstance(history, list) and history:
        newest = history[-1]
        previous = newest.get("previous")
        since = _parse(newest.get("since"))
        changed = (
            previous is not None and since is not None and (today - since).days <= PRICE_CHANGE_DAYS
        )
    payee = str(payload["payee"])
    source = usage_source(payee)
    last = used.get(source) if source else None
    unused = (
        (today - last).days if last is not None and (today - last).days >= UNUSED_DAYS else None
    )
    return SubscriptionView(
        payee=payee,
        cadence=cadence,
        amount=amount,
        monthly_amount=round(amount / 12 if cadence == "yearly" else amount, 2),
        next_charge=date.fromisoformat(str(payload["next_charge"])),
        price_changed=bool(changed),
        previous_amount=float(previous) if previous is not None else None,
        last_used=last.isoformat() if last else UNKNOWN,
        unused_days=unused,
        not_used_in_60_days=unused is not None,
    )


def cost_line(items: list[SubscriptionView], currency: str = "kr") -> str | None:
    if not items:
        return None
    total = round(sum(i.monthly_amount for i in items))
    return f"{len(items)} subscriptions cost about {total} {currency} a month."
