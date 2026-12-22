from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.lumps_job import store_projection
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 2, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


def _tx(d: str, amount: float, cat: str) -> Record:
    payload = {
        "id": f"{d}-{cat}",
        "date": d,
        "amount": amount,
        "category_id": cat,
        "category_name": cat,
        "deleted": False,
        "splits": [],
    }
    return Record("ynab", "transaction", f"{d}-{cat}", payload, NOW)


def test_store_projection_writes_one_record_per_month_without_categories(
    settings: Settings, session: Session
) -> None:
    repo = Repository(session)
    y, m = 2024, 3
    while (y, m) <= (2026, 2):
        repo.upsert_record(_tx(f"{y}-{m:02d}-01", -9500, "Rent"))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    repo.upsert_record(_tx("2024-03-14", -2400, "Insurance"))
    repo.upsert_record(_tx("2025-03-16", -2520, "Insurance"))
    session.flush()

    assert store_projection(repo, settings, FixedClock(NOW)) == 6

    rows = {r.external_id: r for r in repo.list_records("lumps", "projection")}
    assert sorted(rows) == [f"2026-0{i}" for i in range(3, 9)]
    assert rows["2026-03"].payload == {
        "month": "2026-03",
        "expected": 2520.0,
        "low": 1890.0,
        "high": 3150.0,
    }


def test_store_projection_stores_nothing_without_history(
    settings: Settings, session: Session
) -> None:
    repo = Repository(session)
    assert store_projection(repo, settings, FixedClock(NOW)) == 0
    assert repo.list_records("lumps", "projection") == []
