from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.garmin.client import (
    Activity,
    DailySummary,
    GarminAuthError,
    GarminRateLimitError,
)
from homeserver.sources.garmin.source import (
    BACKFILL_DAYS,
    DAILY_BATCH,
    GarminSource,
    Known,
)

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def _activity(ident: int, start: str = "2026-11-24 07:30:00") -> Activity:
    return Activity(ident, "Run", "running", start, 5000, 1800, 300, 150)


class FakeClient:
    def __init__(self) -> None:
        self.activity_calls: list[tuple[str, str]] = []
        self.daily_calls: list[str] = []
        self.activities = [_activity(1), _activity(2, "2026-06-01 18:00:00")]
        self.fail_daily_after: int | None = None
        self.error: Exception | None = None

    def fetch_activities(self, start: str, end: str) -> list[Activity]:
        if self.error:
            raise self.error
        self.activity_calls.append((start, end))
        return self.activities

    def fetch_daily(self, day: str) -> DailySummary:
        if self.fail_daily_after is not None and len(self.daily_calls) >= self.fail_daily_after:
            raise GarminRateLimitError("429")
        self.daily_calls.append(day)
        return DailySummary(day, 25000, 52, 9000)


def _source(client: FakeClient, known: Known | None = None) -> GarminSource:
    return GarminSource(
        client,
        lambda: known or Known(has_activities=False, days=set()),
        TZ,
        120,
        720,
        now=lambda: NOW,
    )


async def test_first_run_backfills_a_year_of_activities_and_a_batch_of_days() -> None:
    client = FakeClient()
    records = await _source(client).fetch()

    assert client.activity_calls == [("2025-11-25", "2026-11-25")]
    assert BACKFILL_DAYS == 365
    # newest first: today and yesterday, then the newest missing days, bounded per run
    assert client.daily_calls[:2] == ["2026-11-25", "2026-11-24"]
    assert len(client.daily_calls) == DAILY_BATCH
    assert len(set(client.daily_calls)) == DAILY_BATCH
    assert min(client.daily_calls) >= "2025-11-25"
    kinds = sorted({r.kind for r in records})
    assert kinds == ["activity", "daily_summary"]
    assert {r.source for r in records} == {"garmin"}


async def test_activity_record_shape() -> None:
    records = await _source(FakeClient()).fetch()
    [first] = [r for r in records if r.kind == "activity" and r.external_id == "1"]
    assert first.payload == {
        "id": 1,
        "name": "Run",
        "type": "running",
        "start_local": "2026-11-24 07:30:00",
        "distance_m": 5000,
        "duration_s": 1800,
        "calories": 300,
        "avg_hr": 150,
    }
    # local Copenhagen time (UTC+1 in November) stored as UTC
    assert first.observed_at == datetime(2026, 11, 24, 6, 30, tzinfo=UTC)


async def test_daily_record_shape() -> None:
    records = await _source(FakeClient()).fetch()
    [today] = [r for r in records if r.kind == "daily_summary" and r.external_id == "2026-11-25"]
    assert today.payload == {
        "day": "2026-11-25",
        "sleep_seconds": 25000,
        "resting_hr": 52,
        "steps": 9000,
    }
    assert today.observed_at == datetime(2026, 11, 24, 23, 0, tzinfo=UTC)  # local midnight


async def test_incremental_run_uses_short_window_and_only_missing_old_days() -> None:
    client = FakeClient()
    all_days = {
        (date(2026, 11, 25).fromordinal(date(2026, 11, 25).toordinal() - i)).isoformat()
        for i in range(BACKFILL_DAYS + 1)
    }
    known = Known(has_activities=True, days=all_days - {"2026-11-20"})
    await _source(client, known).fetch()

    assert client.activity_calls == [("2026-11-18", "2026-11-25")]
    assert client.daily_calls == ["2026-11-25", "2026-11-24", "2026-11-20"]


async def test_rate_limit_after_progress_keeps_what_was_fetched() -> None:
    client = FakeClient()
    client.fail_daily_after = 3
    records = await _source(client).fetch()
    assert len([r for r in records if r.kind == "daily_summary"]) == 3
    assert len([r for r in records if r.kind == "activity"]) == 2


async def test_rate_limit_with_nothing_fetched_raises() -> None:
    client = FakeClient()
    client.error = GarminRateLimitError("429")
    with pytest.raises(GarminRateLimitError):
        await _source(client).fetch()


async def test_auth_error_propagates_so_it_shows_on_the_stale_surface() -> None:
    client = FakeClient()
    client.error = GarminAuthError("no garmin token")
    with pytest.raises(GarminAuthError):
        await _source(client).fetch()


def _settings(**extra: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_registry_without_token_or_credentials_has_no_garmin(tmp_path: object) -> None:
    settings = _settings(garmin_token_file=str(tmp_path) + "/none")
    assert "garmin" not in [s.name for s in default_registry(settings).all()]


def test_registry_with_token_file_has_garmin(tmp_path: object) -> None:
    from pathlib import Path

    token = Path(str(tmp_path)) / "token"
    token.write_text("tok")
    settings = _settings(garmin_token_file=str(token))
    [source] = [s for s in default_registry(settings).all() if s.name == "garmin"]
    assert (source.interval_minutes, source.max_age_minutes) == (120, 720)


async def test_backfill_fetches_activities_and_each_day_of_the_window() -> None:
    client = FakeClient()
    start = datetime(2026, 11, 20, 23, 0, tzinfo=UTC)  # 2026-11-21 00:00 local
    end = datetime(2026, 11, 23, 23, 0, tzinfo=UTC)  # 2026-11-24 00:00 local, exclusive
    records = await _source(client).backfill(start, end)

    assert client.activity_calls == [("2026-11-21", "2026-11-23")]
    assert client.daily_calls == ["2026-11-21", "2026-11-22", "2026-11-23"]
    assert sorted(r.external_id for r in records if r.kind == "daily_summary") == client.daily_calls
    assert {r.external_id for r in records if r.kind == "activity"} == {"1", "2"}


async def test_backfill_keeps_progress_on_a_rate_limit() -> None:
    client = FakeClient()
    client.fail_daily_after = 1
    start = datetime(2026, 11, 20, 23, 0, tzinfo=UTC)
    end = datetime(2026, 11, 23, 23, 0, tzinfo=UTC)
    records = await _source(client).backfill(start, end)
    assert [r.external_id for r in records if r.kind == "daily_summary"] == ["2026-11-21"]
