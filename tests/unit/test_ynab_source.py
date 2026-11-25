import contextlib
from datetime import UTC, datetime

from homeserver.sources.ynab.client import (
    Account,
    Category,
    Delta,
    MonthBudget,
    ScheduledTransaction,
)
from homeserver.sources.ynab.source import YnabSource

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def acct(id_: str, balance: float, deleted: bool = False) -> Account:
    return Account(id_, f"Account {id_}", "checking", True, False, deleted, balance)


def sched(id_: str, deleted: bool = False) -> ScheduledTransaction:
    return ScheduledTransaction(id_, "2026-12-01", "monthly", -99.0, "Subs", deleted)


class FakeApi:
    def __init__(self) -> None:
        self.account_calls: list[int | None] = []
        self.scheduled_calls: list[int | None] = []
        self.account_deltas = [
            Delta([acct("a1", 10.0), acct("a2", 20.0)], 5),
            Delta([acct("a1", 15.0), acct("a2", 20.0, deleted=True)], 6),
        ]
        self.scheduled_deltas = [Delta([sched("s1")], 3), Delta([], 4)]
        self.fail = False

    async def get_currency(self) -> str:
        if self.fail:
            raise RuntimeError("boom")
        return "DKK"

    async def get_month(self, month: str = "current") -> MonthBudget:
        return MonthBudget("2026-11-01", [Category("c1", "Bills", "Rent", 5000.0, -4500.0, 500.0)])

    async def get_accounts(self, since: int | None = None) -> Delta[Account]:
        self.account_calls.append(since)
        return self.account_deltas[len(self.account_calls) - 1]

    async def get_scheduled_transactions(
        self, since: int | None = None
    ) -> Delta[ScheduledTransaction]:
        self.scheduled_calls.append(since)
        return self.scheduled_deltas[len(self.scheduled_calls) - 1]


async def test_first_run_returns_all_record_kinds() -> None:
    source = YnabSource(FakeApi(), 30, 360, now=lambda: NOW)
    records = await source.fetch()

    by_kind = {(r.kind, r.external_id): r for r in records}
    assert by_kind[("budget", "settings")].payload == {"currency": "DKK"}
    cat = by_kind[("category", "2026-11-01:c1")]
    assert cat.payload["balance"] == 500.0 and cat.payload["month"] == "2026-11-01"
    assert by_kind[("account", "a1")].payload["balance"] == 10.0
    assert ("scheduled", "s1") in by_kind
    assert all(r.source == "ynab" and r.observed_at == NOW for r in records)
    assert (source.name, source.max_age_minutes) == ("ynab", 360)


async def test_second_run_requests_only_deltas_and_keeps_the_merged_set() -> None:
    api = FakeApi()
    source = YnabSource(api, 30, 360, now=lambda: NOW)
    await source.fetch()
    records = await source.fetch()

    assert api.account_calls == [None, 5]
    assert api.scheduled_calls == [None, 3]
    by_id = {r.external_id: r for r in records if r.kind == "account"}
    assert by_id["a1"].payload["balance"] == 15.0
    assert by_id["a2"].payload["deleted"] is True
    assert ("scheduled", "s1") in {(r.kind, r.external_id) for r in records}


async def test_failed_run_does_not_advance_the_knowledge() -> None:
    api = FakeApi()
    source = YnabSource(api, 30, 360, now=lambda: NOW)
    api.fail = True
    with contextlib.suppress(RuntimeError):
        await source.fetch()
    api.fail = False
    await source.fetch()

    assert api.account_calls == [None]


async def test_no_payee_or_memo_in_any_payload() -> None:
    records = await YnabSource(FakeApi(), 30, 360, now=lambda: NOW).fetch()
    text = repr([r.payload for r in records]).lower()
    assert "payee" not in text and "memo" not in text


async def test_daily_total_sums_left_to_spend_per_local_day() -> None:
    from zoneinfo import ZoneInfo

    class Api(FakeApi):
        async def get_month(self, month: str = "current") -> MonthBudget:
            return MonthBudget(
                "2026-11-01",
                [
                    Category("c1", "Bills", "Rent", 5000.0, -4500.0, 500.0),
                    Category("c2", "Fun", "Cinema", 300.0, -400.0, -100.0),
                    Category("c3", "Credit Card Payments", "Visa", 0.0, 0.0, 999.0),
                    Category("c4", "Internal Master Category", "Inflow", 0.0, 0.0, 999.0),
                ],
            )

    late = datetime(2026, 11, 25, 23, 30, tzinfo=UTC)  # already the 26th in Copenhagen
    source = YnabSource(Api(), 30, 360, now=lambda: late, tz=ZoneInfo("Europe/Copenhagen"))
    records = await source.fetch()

    (total,) = [r for r in records if r.kind == "daily_total"]
    assert total.external_id == "2026-11-26"
    assert total.payload == {"day": "2026-11-26", "left_to_spend": 400.0}
