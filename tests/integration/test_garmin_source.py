from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from homeserver.main import _garmin_known_reader
from homeserver.sources.base import run_source
from homeserver.sources.garmin.client import Activity, DailySummary, GarminAuthError
from homeserver.sources.garmin.source import DAILY_BATCH, GarminSource, Known
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


class Client:
    def __init__(self) -> None:
        self.activity_calls: list[tuple[str, str]] = []
        self.daily_calls: list[str] = []
        self.fail = False

    def fetch_activities(self, start: str, end: str) -> list[Activity]:
        self.activity_calls.append((start, end))
        if self.fail:
            raise GarminAuthError("no garmin token")
        return [Activity(7, "Ride", "cycling", "2026-11-24 08:00:00", 20000, 3600, None, None)]

    def fetch_daily(self, day: str) -> DailySummary:
        self.daily_calls.append(day)
        return DailySummary(day, None, 50, 8000)


async def test_backfill_then_incremental_against_postgres(session: Session) -> None:
    repo = Repository(session)
    client = Client()

    def known() -> Known:
        return _garmin_known_reader(lambda: _Ctx(repo))()

    source = GarminSource(client, known, ZoneInfo("Europe/Copenhagen"), 120, 720, now=lambda: NOW)
    await run_source(source, repo, FixedClock(NOW))

    assert client.activity_calls == [("2025-11-25", "2026-11-25")]
    assert len(repo.list_records("garmin", "daily_summary")) == DAILY_BATCH
    assert len(repo.list_records("garmin", "activity")) == 1

    await run_source(source, repo, FixedClock(NOW))
    assert client.activity_calls[1] == ("2026-11-18", "2026-11-25")  # incremental window
    # second batch continued the backfill without repeating days already stored
    assert len(repo.list_records("garmin", "daily_summary")) == 2 * DAILY_BATCH - 2
    status = repo.get_status("garmin")
    assert status is not None and status.last_error is None


async def test_auth_failure_is_recorded_and_stores_nothing(session: Session) -> None:
    repo = Repository(session)
    client = Client()
    client.fail = True
    source = GarminSource(
        client,
        lambda: Known(False, set()),
        ZoneInfo("Europe/Copenhagen"),
        120,
        720,
        now=lambda: NOW,
    )
    await run_source(source, repo, FixedClock(NOW))
    status = repo.get_status("garmin")
    assert status is not None and status.last_error == "no garmin token"
    assert repo.list_records("garmin", "activity") == []


class _Ctx:
    def __init__(self, repo: Repository) -> None:
        self._repo = repo

    def __enter__(self) -> Repository:
        return self._repo

    def __exit__(self, *args: object) -> None:
        return None
