from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.runway import RunwayItem, is_urgent, urgent_items
from homeserver.sources.base import Record
from homeserver.sources.runway.source import RunwaySource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
GB = 1_000_000_000


def item(name: str, days: float | None) -> RunwayItem:
    return RunwayItem(name, days, "hint", None if days is not None else "unknown")


def test_urgency_thresholds_per_kind() -> None:
    assert is_urgent(item("google", 13.9))
    assert not is_urgent(item("google", 14.0))
    assert is_urgent(item("disk:/", 29.0))
    assert not is_urgent(item("disk:/", 31.0))
    assert is_urgent(item("backup", 0.5))
    assert not is_urgent(item("backup", 2.0))
    assert not is_urgent(item("garmin", None))


def test_urgent_items_keeps_order_and_caps() -> None:
    items = [item("a", 1), item("b", 2), item("c", 3), item("d", 4), item("e", None)]
    assert [i.name for i in urgent_items(items, limit=3)] == ["a", "b", "c"]


async def test_source_records_one_row_per_known_item() -> None:
    settings = Settings(database_url="postgresql://x/test", home_lat=55.68, home_lon=12.57)
    metrics = {
        "disks": [{"path": "/", "total_bytes": 100 * GB, "used_bytes": GB, "free_bytes": 99 * GB}],
        "backup_age_minutes": 1440.0,
    }
    server = Record("server", "metrics", "m", metrics, NOW)

    class FakeRepo:
        def latest_record(self, source: str, kind: str) -> Record:
            return server

        def list_records(self, *a: Any, **k: Any) -> list[Record]:
            return [server]

        def get_oauth_token(self, provider: str) -> None:
            return None

    @contextmanager
    def open_repo() -> Iterator[Any]:
        yield FakeRepo()

    source = RunwaySource(settings, open_repo, FixedClock(NOW), 60, 180)
    records = await source.fetch()

    assert [(r.source, r.kind, r.payload["name"]) for r in records] == [
        ("runway", "days_left", "backup")
    ]
    assert records[0].payload["days_left"] == 2.0
    assert records[0].observed_at == NOW
    assert records[0].external_id == f"backup|{NOW.isoformat()}"


def test_registry_has_runway_only_with_a_repository() -> None:
    settings = Settings(database_url="postgresql://x/test", home_lat=55.68, home_lon=12.57)
    assert "runway" not in [s.name for s in default_registry(settings).all()]
    assert "runway" in [s.name for s in default_registry(settings, _noop).all()]


@contextmanager
def _noop() -> Iterator[Repository]:
    raise RuntimeError("not opened")
    yield  # pragma: no cover


async def test_source_never_snapshots_subscription_charges() -> None:
    settings = Settings(database_url="postgresql://x/test", home_lat=55.68, home_lon=12.57)
    sub = Record(
        "ynab", "subscription", "netflix", {"payee": "Netflix", "next_charge": "2026-12-01"}, NOW
    )

    class FakeRepo:
        def latest_record(self, source: str, kind: str) -> None:
            return None

        def list_records(self, source: str, kind: str, *a: Any, **k: Any) -> list[Record]:
            return [sub] if kind == "subscription" else []

        def get_oauth_token(self, provider: str) -> None:
            return None

    @contextmanager
    def open_repo() -> Iterator[Any]:
        yield FakeRepo()

    records = await RunwaySource(settings, open_repo, FixedClock(NOW), 60, 180).fetch()

    assert "Netflix" not in repr([r.payload for r in records])
