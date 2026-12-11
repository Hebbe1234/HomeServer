"""YNAB API v1 client (read-only): aggregates plus transactions with date, amount, category only.

Checked against the API docs (https://api.ynab.com/v1):

- Auth is a personal access token as `Authorization: Bearer ...`.
- Rate limit: 200 requests per hour per token; HTTP 429 when exceeded.
- Amounts are milliunits: 1000 milliunits = 1 currency unit (so 12340 is 12.34).
- Delta requests: the list endpoints (accounts, scheduled transactions, transactions) take
  `last_knowledge_of_server` and answer with only what changed since, plus a new
  `server_knowledge` to send next time. Deleted rows come back flagged `deleted: true`.
- Currency comes from `GET /budgets/{id}/settings` (`currency_format.iso_code`).

Transactions are parsed down to id, date, amount, category id and name (split transactions keep
their sub-transaction amounts and categories), the payee name and whether it is a transfer. The
payee lives in memory only, for the subscription detector: it is never written to a `transaction`
record. Memo and account are dropped in the parser and never kept. `GET /transactions` takes
`since_date` for the first (back-fill) call and `last_knowledge_of_server` afterwards. The token
is only sent in the Authorization header and never appears in an exception message.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

BASE_URL = "https://api.ynab.com/v1/"
TIMEOUT_SECONDS = 20.0


class YnabError(Exception):
    """YNAB could not be reached or returned an unusable response (no token, no body)."""


def milliunits_to_units(value: int) -> float:
    return round(value / 1000, 2)


@dataclass(frozen=True)
class Category:
    id: str
    group: str
    name: str
    budgeted: float
    activity: float
    balance: float  # what is left (negative: overspent)


@dataclass(frozen=True)
class MonthBudget:
    month: str  # first day of the month, ISO date
    categories: list[Category]


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    type: str
    on_budget: bool
    closed: bool
    deleted: bool
    balance: float


@dataclass(frozen=True)
class ScheduledTransaction:
    """Only date, amount and category: no payee and no memo."""

    id: str
    date_next: str  # ISO date
    frequency: str
    amount: float
    category: str | None
    deleted: bool


@dataclass(frozen=True)
class TransactionSplit:
    """One part of a split transaction: amount and category only."""

    amount: float
    category_id: str | None
    category_name: str | None


@dataclass(frozen=True)
class Transaction:
    """Date, amount, category and (in memory only) payee: no memo, no account."""

    id: str
    date: str  # ISO date
    amount: float  # negative: money out
    category_id: str | None
    category_name: str | None
    deleted: bool
    splits: list[TransactionSplit]
    payee_name: str | None = None  # in-memory only, never stored on a transaction record
    transfer: bool = False  # a move between own accounts


@dataclass(frozen=True)
class Delta[T]:
    items: list[T]
    server_knowledge: int


class YnabClient:
    def __init__(self, token: str, budget_id: str, http: httpx.AsyncClient | None = None) -> None:
        self._headers = {"Authorization": f"Bearer {token}"}
        self._budget = f"budgets/{budget_id}/"
        self._http = http

    async def get_currency(self) -> str:
        data = await self._get("settings", {})
        settings = data.get("settings")
        fmt = settings.get("currency_format") if isinstance(settings, dict) else None
        iso = fmt.get("iso_code") if isinstance(fmt, dict) else None
        if not isinstance(iso, str) or not iso:
            raise YnabError("ynab settings have no currency")
        return iso

    async def get_month(self, month: str = "current") -> MonthBudget:
        """One month (`current` or `YYYY-MM-01`) with its categories, without deleted and hidden."""
        data = await self._get(f"months/{month}", {})
        raw = data.get("month")
        if not isinstance(raw, dict):
            raise YnabError("ynab response has no month")
        cats = raw.get("categories")
        if not isinstance(cats, list):
            raise YnabError("ynab response has no month categories")
        label = raw.get("month")
        if not isinstance(label, str):
            raise YnabError("ynab month has no date")
        return MonthBudget(
            label,
            [
                _parse_category(c)
                for c in cats
                if isinstance(c, dict) and not c.get("deleted") and not c.get("hidden")
            ],
        )

    async def get_accounts(self, since: int | None = None) -> Delta[Account]:
        data = await self._get("accounts", _delta(since))
        return Delta([_parse_account(a) for a in _list(data, "accounts")], _knowledge(data))

    async def get_scheduled_transactions(
        self, since: int | None = None
    ) -> Delta[ScheduledTransaction]:
        data = await self._get("scheduled_transactions", _delta(since))
        items = [_parse_scheduled(s) for s in _list(data, "scheduled_transactions")]
        return Delta(items, _knowledge(data))

    async def get_transactions(
        self, since_date: date, since_knowledge: int | None = None
    ) -> Delta[Transaction]:
        """First call back-fills from `since_date`; with a knowledge only changes come back."""
        params = _delta(since_knowledge) or {"since_date": since_date.isoformat()}
        data = await self._get("transactions", params)
        return Delta([_parse_transaction(t) for t in _list(data, "transactions")], _knowledge(data))

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = BASE_URL + self._budget + path
        try:
            if self._http is not None:
                response = await self._http.get(url, params=params, headers=self._headers)
            else:
                async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as http:
                    response = await http.get(url, params=params, headers=self._headers)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                raise YnabError("ynab rejected the access token (HTTP 401)") from None
            if status == 429:
                raise YnabError("ynab rate limit hit (HTTP 429)") from None
            raise YnabError(f"ynab request failed: HTTP {status}") from None
        except httpx.HTTPError as exc:
            raise YnabError(f"ynab request failed: {type(exc).__name__}") from None
        except ValueError:
            raise YnabError("ynab returned a non-JSON body") from None
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict):
            raise YnabError("ynab returned an unexpected response")
        return data


def _delta(since: int | None) -> dict[str, Any]:
    return {} if since is None else {"last_knowledge_of_server": since}


def _list(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    raw = data.get(key)
    if not isinstance(raw, list) or not all(isinstance(i, dict) for i in raw):
        raise YnabError(f"ynab response has no {key} list")
    return raw


def _knowledge(data: dict[str, Any]) -> int:
    value = data.get("server_knowledge")
    if not isinstance(value, int) or isinstance(value, bool):
        raise YnabError("ynab response has no server_knowledge")
    return value


def _milli(item: dict[str, Any], key: str) -> float:
    value = item.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise YnabError(f"ynab item has a malformed {key}")
    return milliunits_to_units(value)


def _text(item: dict[str, Any], key: str) -> str:
    value = item.get(key)
    if not isinstance(value, str):
        raise YnabError(f"ynab item has a malformed {key}")
    return value


def _parse_category(item: dict[str, Any]) -> Category:
    return Category(
        id=_text(item, "id"),
        group=_text(item, "category_group_name"),
        name=_text(item, "name"),
        budgeted=_milli(item, "budgeted"),
        activity=_milli(item, "activity"),
        balance=_milli(item, "balance"),
    )


def _parse_account(item: dict[str, Any]) -> Account:
    return Account(
        id=_text(item, "id"),
        name=_text(item, "name"),
        type=_text(item, "type"),
        on_budget=bool(item.get("on_budget")),
        closed=bool(item.get("closed")),
        deleted=bool(item.get("deleted")),
        balance=_milli(item, "balance"),
    )


def _parse_scheduled(item: dict[str, Any]) -> ScheduledTransaction:
    category = item.get("category_name")
    return ScheduledTransaction(
        id=_text(item, "id"),
        date_next=_text(item, "date_next"),
        frequency=_text(item, "frequency"),
        amount=_milli(item, "amount"),
        category=category if isinstance(category, str) else None,
        deleted=bool(item.get("deleted")),
    )


def _opt_text(item: dict[str, Any], key: str) -> str | None:
    value = item.get(key)
    return value if isinstance(value, str) else None


def _parse_transaction(item: dict[str, Any]) -> Transaction:
    raw_splits = item.get("subtransactions")
    splits = [
        TransactionSplit(
            _milli(s, "amount"), _opt_text(s, "category_id"), _opt_text(s, "category_name")
        )
        for s in (raw_splits if isinstance(raw_splits, list) else [])
        if isinstance(s, dict) and not s.get("deleted")
    ]
    return Transaction(
        id=_text(item, "id"),
        date=_text(item, "date"),
        amount=_milli(item, "amount"),
        category_id=_opt_text(item, "category_id"),
        category_name=_opt_text(item, "category_name"),
        deleted=bool(item.get("deleted")),
        splits=splits,
        payee_name=_opt_text(item, "payee_name"),
        transfer=item.get("transfer_account_id") is not None,
    )
