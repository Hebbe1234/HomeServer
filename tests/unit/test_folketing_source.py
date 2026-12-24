from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any

import pytest

from homeserver.sources.base import Record
from homeserver.sources.folketing.client import Bill, FolketingFetchError
from homeserver.sources.folketing.source import FolketingSource
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
TOPICS = ["elafgift", "bibliotek"]


def bill(bill_id: int, title: str, status_id: int = 11, next_vote: date | None = None) -> Bill:
    return Bill(
        id=bill_id,
        number=f"L {bill_id}",
        title=title,
        summary="",
        status_id=status_id,
        status={11: "Anmeldt", 12: "Fremsat"}.get(status_id, "?"),
        vote_conclusion="",
        next_vote=next_vote,
        updated=datetime(2026, 12, 23, 9, 0),
    )


class Store:
    """Stands in for the repository: serves back what earlier runs stored."""

    def __init__(self, extra: list[Record] | None = None) -> None:
        self.records: list[Record] = list(extra or [])

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return [r for r in self.records if (r.source, r.kind) == (source, kind)]

    def latest_record(self, source: str, kind: str) -> Record | None:
        found = self.list_records(source, kind)
        return found[-1] if found else None


def make(
    bills: list[Bill], store: Store, calls: list[tuple[datetime, date]] | None = None
) -> FolketingSource:
    async def fetcher(since: datetime, today: date) -> list[Bill]:
        if calls is not None:
            calls.append((since, today))
        return bills

    @contextmanager
    def open_repo() -> Iterator[Any]:
        yield store

    return FolketingSource(
        TOPICS, 1440, 2880, open_repo, FixedClock(NOW), "Europe/Copenhagen", fetcher
    )


async def run(source: FolketingSource, store: Store) -> list[Record]:
    records = await source.fetch()
    store.records.extend(records)
    return records


def kinds(records: list[Record]) -> list[str]:
    return [r.kind for r in records]


async def test_first_run_stores_matching_bill_and_history_but_not_unrelated() -> None:
    store = Store()
    source = make(
        [bill(1, "Lov om elafgift", next_vote=date(2026, 12, 30)), bill(2, "Lov om fiskeri")],
        store,
    )
    records = await run(source, store)
    assert sorted(kinds(records)) == ["bill", "cursor", "stage_change"]
    stored = next(r for r in records if r.kind == "bill")
    assert stored.external_id == "1"
    assert stored.payload["matched_topics"] == ["elafgift"]
    assert stored.payload["status"] == "Anmeldt"
    assert stored.payload["next_vote"] == "2026-12-30"
    assert stored.payload["title"] == "Lov om elafgift"
    change = next(r for r in records if r.kind == "stage_change")
    assert change.payload["id"] == 1
    assert change.payload["status"] == "Anmeldt"


async def test_first_run_reads_a_month_back_then_resumes_from_cursor() -> None:
    calls: list[tuple[datetime, date]] = []
    store = Store()
    source = make([], store, calls)
    await run(source, store)
    since, today = calls[0]
    assert today == date(2026, 12, 24)
    assert since == datetime(2026, 11, 24, 13, 0)  # 30 days before NOW in Copenhagen time
    await run(source, store)
    assert calls[1][0] == datetime(2026, 12, 24, 13, 0)  # cursor: the previous run's local time


async def test_second_run_with_unchanged_data_stores_nothing_new() -> None:
    store = Store()
    data = [bill(1, "Lov om elafgift")]
    await run(make(data, store), store)
    second = await run(make(data, store), store)
    assert kinds(second) == ["cursor"]


async def test_stage_change_updates_bill_and_adds_history_record() -> None:
    store = Store()
    await run(make([bill(1, "Lov om elafgift", 11)], store), store)
    second = await run(make([bill(1, "Lov om elafgift", 12)], store), store)
    assert sorted(kinds(second)) == ["bill", "cursor", "stage_change"]
    history = [r for r in store.records if r.kind == "stage_change"]
    assert len({r.external_id for r in history}) == 2
    assert next(r for r in second if r.kind == "bill").payload["status"] == "Fremsat"


async def test_next_vote_date_change_counts_as_change() -> None:
    store = Store()
    await run(make([bill(1, "Lov om elafgift", next_vote=date(2026, 12, 30))], store), store)
    second = await run(
        make([bill(1, "Lov om elafgift", next_vote=date(2027, 1, 14))], store), store
    )
    assert "stage_change" in kinds(second)


async def test_budget_category_names_become_topics() -> None:
    cats = [
        Record("ynab", "category", "m:1", {"name": "Groceries", "group": "Needs"}, NOW),
        Record("ynab", "category", "m:2", {"name": "Bil", "group": "Needs"}, NOW),
    ]
    store = Store(cats)
    records = await run(make([bill(3, "Lov om Groceries moms")], store), store)
    stored = next(r for r in records if r.kind == "bill")
    assert stored.payload["matched_topics"] == ["Groceries"]


async def test_failed_fetch_raises_and_stores_nothing() -> None:
    store = Store()

    async def broken(since: datetime, today: date) -> list[Bill]:
        raise FolketingFetchError("HTTP 503")

    @contextmanager
    def open_repo() -> Iterator[Any]:
        yield store

    source = FolketingSource(
        TOPICS, 1440, 2880, open_repo, FixedClock(NOW), "Europe/Copenhagen", broken
    )
    with pytest.raises(FolketingFetchError):
        await source.fetch()
    assert store.records == []


def test_registry_registers_folketing_by_default_and_can_switch_it_off() -> None:
    from homeserver.core.config import Settings
    from homeserver.main import default_registry

    def noop() -> Iterator[Any]:
        raise RuntimeError("not opened")
        yield

    open_repo = contextmanager(noop)
    base: dict[str, Any] = {
        "database_url": "postgresql://x/test",
        "home_lat": 57.0,
        "home_lon": 9.9,
    }
    on = default_registry(Settings(**base), open_repo)
    off = default_registry(Settings(**base, folketing_enabled=False), open_repo)
    assert "folketing" in [s.name for s in on.all()]
    assert "folketing" not in [s.name for s in off.all()]
