from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.meter.client import (
    Charges,
    Fee,
    MeterAuthError,
    MeterDay,
    Tariff,
)
from homeserver.sources.meter.source import MeterSource

TODAY = date(2026, 3, 10)
NOW = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)


def day(d: date, v: float = 0.5, n: int = 24) -> MeterDay:
    return MeterDay(d, [v] * n, ["A01"] * n)


CHARGES = Charges(
    [Tariff("Nettarif", [0.1, 0.2])], [Fee("Abonnement", 49.0)], [Fee("Elafgift", 0.0)]
)


class FakeClient:
    def __init__(self, days: list[MeterDay] | None = None) -> None:
        self.days = days or []
        self.calls: list[tuple[date, date]] = []
        self.charges = CHARGES
        self.error: Exception | None = None

    async def fetch_time_series(self, first: date, last: date, **_: Any) -> list[MeterDay]:
        if self.error:
            raise self.error
        self.calls.append((first, last))
        return [d for d in self.days if first <= d.day <= last]

    async def fetch_charges(self) -> Charges:
        if self.error:
            raise self.error
        return self.charges


def source(client: FakeClient | None) -> MeterSource:
    return MeterSource(client, 1440, 2880, now=lambda: NOW)


async def test_fetch_stores_one_record_per_day_and_a_charges_snapshot() -> None:
    client = FakeClient([day(date(2026, 3, 8)), day(date(2026, 3, 9), 1.0)])
    records = await source(client).fetch()

    days = [r for r in records if r.kind == "meter_day"]
    assert [r.external_id for r in days] == ["2026-03-08", "2026-03-09"]
    assert days[1].payload == {
        "day": "2026-03-09",
        "kwh": [1.0] * 24,
        "quality": ["A01"] * 24,
        "total_kwh": 24.0,
    }
    # observed_at is the start of the local day (Copenhagen is UTC+1 in March before DST).
    assert days[1].observed_at == datetime(2026, 3, 8, 23, tzinfo=UTC)
    (charges,) = [r for r in records if r.kind == "meter_charges"]
    assert charges.external_id == "current"
    assert charges.payload["tariffs"] == [{"name": "Nettarif", "hourly": [0.1, 0.2]}]
    assert charges.payload["subscriptions"] == [{"name": "Abonnement", "dkk": 49.0}]
    assert charges.payload["fees"] == [{"name": "Elafgift", "dkk": 0.0}]


async def test_fetch_asks_for_a_recent_window_ending_yesterday() -> None:
    client = FakeClient()
    await source(client).fetch()
    ((first, last),) = client.calls
    assert last == TODAY - timedelta(days=1)
    assert (last - first).days >= 7  # late and revised days are picked up again


async def test_rerun_is_idempotent_and_a_revised_day_replaces_the_old_one() -> None:
    client = FakeClient([day(date(2026, 3, 9), 0.5)])
    first = await source(client).fetch()
    again = await source(client).fetch()
    assert [(r.kind, r.external_id, r.payload) for r in first] == [
        (r.kind, r.external_id, r.payload) for r in again
    ]
    client.days = [day(date(2026, 3, 9), 0.7), day(date(2026, 3, 8))]  # late and revised
    revised = await source(client).fetch()
    by_id = {r.external_id: r for r in revised if r.kind == "meter_day"}
    assert by_id["2026-03-09"].payload["kwh"] == [0.7] * 24  # same external_id: upsert updates
    assert "2026-03-08" in by_id


async def test_failure_propagates_so_the_source_stays_stale() -> None:
    client = FakeClient()
    client.error = MeterAuthError("rejected")
    with pytest.raises(MeterAuthError):
        await source(client).fetch()


async def test_idle_without_a_client_reports_unconfigured() -> None:
    s = source(None)
    assert await s.fetch() == []
    assert s.partial_error is not None
    assert "ELOVERBLIK_REFRESH_TOKEN" in s.partial_error
    assert await s.backfill(NOW - timedelta(days=5), NOW) == []


async def test_backfill_runs_in_chunks_and_skips_today() -> None:
    client = FakeClient()
    s = source(client)
    assert callable(getattr(s, "backfill", None))
    start = datetime(2024, 3, 10, tzinfo=UTC)
    await s.backfill(start, NOW)
    assert len(client.calls) > 1
    assert client.calls[0][0] == date(2024, 3, 10)
    assert client.calls[-1][1] == TODAY - timedelta(days=1)
    for (_, prev_last), (nxt_first, _) in zip(client.calls, client.calls[1:], strict=False):
        assert nxt_first == prev_last + timedelta(days=1)  # no gap, no overlap
    assert all((last - first).days < 366 for first, last in client.calls)


async def test_backfill_returns_day_records_only() -> None:
    client = FakeClient([day(date(2026, 3, 1))])
    records = await source(client).backfill(datetime(2026, 2, 20, tzinfo=UTC), NOW)
    assert [(r.kind, r.external_id) for r in records] == [("meter_day", "2026-03-01")]


def _settings(**extra: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_registered_always_and_idle_without_secrets() -> None:
    names = [s.name for s in default_registry(_settings()).all()]
    assert "meter" in names


def test_interval_has_a_24_hour_minimum() -> None:
    with pytest.raises(ValueError):
        _settings(meter_interval_minutes=60)
    assert _settings().meter_interval_minutes == 1440
