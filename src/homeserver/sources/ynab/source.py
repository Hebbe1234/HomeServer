from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from homeserver.sources.base import Record
from homeserver.sources.ynab.client import (
    Account,
    Delta,
    MonthBudget,
    ScheduledTransaction,
    Transaction,
    YnabClient,
)
from homeserver.subscriptions import Subscription, detect_subscriptions


class YnabApi(Protocol):
    async def get_currency(self) -> str: ...
    async def get_month(self, month: str = "current") -> MonthBudget: ...
    async def get_accounts(self, since: int | None = None) -> Delta[Account]: ...
    async def get_scheduled_transactions(
        self, since: int | None = None
    ) -> Delta[ScheduledTransaction]: ...
    async def get_transactions(
        self, since_date: date, since_knowledge: int | None = None
    ) -> Delta[Transaction]: ...


_BACKFILL_DAYS = 730  # first run: two years of transactions

_IGNORED_GROUPS = {"Internal Master Category", "Credit Card Payments"}


def _subscription_payload(sub: Subscription) -> dict[str, Any]:
    return {
        "payee": sub.payee,
        "cadence": sub.cadence,
        "amount": sub.amount,
        "last_charge": sub.last_charge.isoformat(),
        "next_charge": sub.next_charge.isoformat(),
        "price_history": [
            {"since": p.since.isoformat(), "amount": p.amount, "previous": p.previous}
            for p in sub.price_history
        ],
    }


class YnabSource:
    """Budget data from YNAB as generic records (date, amount, category only; no payee/memo).

    Records: `budget` (currency), `category` (per month: budgeted, activity, balance),
    `daily_total` (total left to spend, one per local day, overwritten by each run so the
    day keeps its last value), `account` and `scheduled` (amount, category and next date only),
    `transaction` (id, date, amount, category id and name, split parts; nothing else),
    `subscription` (payee, cadence, amount, last/next charge, price history; only for series the
    detector marks as recurring, the only record kind with a payee).
    The first run back-fills two years of transactions. Accounts, scheduled transactions and
    transactions are synced with deltas: after the first run only changes
    are requested and merged into an in-memory copy; every run returns the whole merged set, so a
    failed store never loses a delta. Deleted rows stay as `deleted: true` records so readers
    can skip them.
    """

    name = "ynab"

    def __init__(
        self,
        client: YnabApi | YnabClient,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        tz: ZoneInfo | None = None,
    ) -> None:
        self._tz = tz or ZoneInfo("UTC")
        self._client = client
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self._accounts: dict[str, Account] = {}
        self._accounts_knowledge: int | None = None
        self._scheduled: dict[str, ScheduledTransaction] = {}
        self._scheduled_knowledge: int | None = None
        self._transactions: dict[str, Transaction] = {}
        self._transactions_knowledge: int | None = None

    async def fetch(self) -> list[Record]:
        observed_at = self._now()
        currency = await self._client.get_currency()
        month = await self._client.get_month("current")
        accounts = await self._client.get_accounts(self._accounts_knowledge)
        scheduled = await self._client.get_scheduled_transactions(self._scheduled_knowledge)
        since = observed_at.astimezone(self._tz).date() - timedelta(days=_BACKFILL_DAYS)
        transactions = await self._client.get_transactions(since, self._transactions_knowledge)
        # Only advance the knowledge once every call has succeeded.
        for account in accounts.items:
            self._accounts[account.id] = account
        for item in scheduled.items:
            self._scheduled[item.id] = item
        for t in transactions.items:
            self._transactions[t.id] = t
        self._transactions_knowledge = transactions.server_knowledge
        self._accounts_knowledge = accounts.server_knowledge
        self._scheduled_knowledge = scheduled.server_knowledge

        def rec(kind: str, external_id: str, payload: dict[str, Any]) -> Record:
            return Record(self.name, kind, external_id, payload, observed_at)

        records = [rec("budget", "settings", {"currency": currency})]
        for cat in month.categories:
            payload = {**asdict(cat), "month": month.month}
            records.append(rec("category", f"{month.month}:{cat.id}", payload))
        left = sum(c.balance for c in month.categories if c.group not in _IGNORED_GROUPS)
        local_today = observed_at.astimezone(self._tz).date()
        day = local_today.isoformat()
        records.append(rec("daily_total", day, {"day": day, "left_to_spend": round(left, 2)}))
        for account in self._accounts.values():
            records.append(rec("account", account.id, asdict(account)))
        for item in self._scheduled.values():
            records.append(rec("scheduled", item.id, asdict(item)))
        for t in self._transactions.values():
            payload = asdict(t)
            # Payee and transfer flag live in memory only, for the subscription detector.
            payload.pop("payee_name")
            payload.pop("transfer")
            records.append(rec("transaction", t.id, payload))
        # The one place a payee is stored: series the detector marks as recurring.
        for sub in detect_subscriptions(list(self._transactions.values()), local_today):
            records.append(rec("subscription", sub.payee.casefold(), _subscription_payload(sub)))
        return records
