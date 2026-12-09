from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.slow_drives_job import sync_slow_drives
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
SLOW_AT = datetime(2026, 12, 3, 16, 10, tzinfo=UTC)  # Thursday 17:10 Copenhagen


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


def drive(repo: Repository, at: datetime, travel: int, direction: str = "work_to_home") -> None:
    repo.upsert_record(
        Record(
            "commute",
            "drive_time",
            at.isoformat(),
            {"direction": direction, "travel_seconds": travel, "delay_seconds": 0},
            at,
        )
    )


def seed_typical(repo: Repository) -> None:
    # six earlier Thursdays at 17:10, 24 min each, then the slow one (38 min)
    for week in range(1, 7):
        drive(repo, SLOW_AT - timedelta(days=7 * week) + timedelta(minutes=week), 1440)
    drive(repo, SLOW_AT, 2280)


def event(repo: Repository, start: datetime, venue: str = "Gigantium") -> None:
    repo.upsert_record(
        Record(
            "whats_on",
            "event",
            f"e-{start.isoformat()}",
            {
                "kind": "sport",
                "title": "Ice hockey",
                "venue": venue,
                "start": start.isoformat(),
                "end": None,
            },
            NOW,
        )
    )


def run(session: Session, settings: Settings) -> int:
    n = sync_slow_drives(Repository(session), settings, FixedClock(NOW))
    session.flush()
    return n


def test_event_cause_and_idempotent(session: Session, settings: Settings) -> None:
    repo = Repository(session)
    seed_typical(repo)
    event(repo, SLOW_AT + timedelta(minutes=45))
    assert run(session, settings) == 1
    assert run(session, settings) == 1
    rows = repo.list_slow_drives(NOW - timedelta(days=30))
    assert len(rows) == 1
    row = rows[0]
    assert (row.direction, row.cause_kind, row.venue) == ("work_to_home", "event", "Gigantium")
    assert row.cause_label == "Ice hockey at Gigantium 17:55"
    assert row.minutes_lost == 14.0


def test_cause_changes_when_event_data_arrives(session: Session, settings: Settings) -> None:
    repo = Repository(session)
    seed_typical(repo)
    run(session, settings)
    first = repo.list_slow_drives(NOW - timedelta(days=30))
    assert [r.cause_kind for r in first] == ["none"]
    assert first[0].cause_label == "no known cause"
    event(repo, SLOW_AT + timedelta(minutes=30))
    run(session, settings)
    after = repo.list_slow_drives(NOW - timedelta(days=30))
    assert [r.cause_kind for r in after] == ["event"]


def test_weather_cause_and_missing_inputs(session: Session, settings: Settings) -> None:
    repo = Repository(session)
    seed_typical(repo)
    repo.upsert_record(
        Record(
            "weather_forecast",
            "observed_hours",
            "2026-12-03",
            {
                "day": "2026-12-03",
                "hours": [
                    {"time": "2026-12-03T16:00", "temp_c": 4.0, "precip_mm": 2.5, "wind_kmh": 5.0}
                ],
            },
            datetime(2026, 12, 3, tzinfo=UTC),
        )
    )
    run(session, settings)
    rows = repo.list_slow_drives(NOW - timedelta(days=30))
    assert [(r.cause_kind, r.cause_label) for r in rows] == [("weather", "rain")]


def test_holiday_falls_back_to_day_kind(session: Session, settings: Settings) -> None:
    repo = Repository(session)
    base = datetime(2026, 12, 18, 16, 10, tzinfo=UTC)  # Friday
    for week in range(0, 6):
        drive(repo, base - timedelta(days=7 * week) + timedelta(minutes=week), 1440)
    xmas = datetime(2026, 12, 25, 16, 10, tzinfo=UTC)
    drive(repo, xmas, 2280)
    sync_slow_drives(repo, settings, FixedClock(datetime(2026, 12, 26, 12, 0, tzinfo=UTC)))
    session.flush()
    # the holiday sample is excluded from the typical times but can itself be slow
    rows = repo.list_slow_drives(datetime(2026, 12, 1, tzinfo=UTC))
    assert [(r.cause_kind, r.cause_label) for r in rows] == [("day_kind", "Juledag / 1. juledag")]


def test_no_slow_drive_without_enough_samples(session: Session, settings: Settings) -> None:
    repo = Repository(session)
    for week in range(1, 3):
        drive(repo, SLOW_AT - timedelta(days=7 * week), 1440)
    drive(repo, SLOW_AT, 2280)
    assert run(session, settings) == 0
    assert repo.list_slow_drives(NOW - timedelta(days=30)) == []


def test_stale_row_removed_when_no_longer_slow(session: Session, settings: Settings) -> None:
    repo = Repository(session)
    seed_typical(repo)
    run(session, settings)
    # many equally slow later samples in the same slot raise the typical so it is not slow
    for week in range(1, 7):
        drive(repo, SLOW_AT - timedelta(days=7 * week) + timedelta(minutes=10 + week), 2280)
    run(session, settings)
    assert repo.list_slow_drives(NOW - timedelta(days=30)) == []
