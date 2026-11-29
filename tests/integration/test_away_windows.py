from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.queries import away_windows
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

PHONE = "02:00:00:00:00:02"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def test_away_windows_from_stored_calendar_and_presence(
    database_url: str, session: Session
) -> None:
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, presence_device_macs=PHONE
    )
    repo = Repository(session)
    events = [
        {
            "id": "1",
            "summary": "Ferie",
            "start": "2026-12-10",
            "end": "2026-12-15",
            "all_day": True,
        },
        {
            "id": "2",
            "summary": "Ferie",
            "start": "2026-12-20",
            "end": "2026-12-21",
            "all_day": True,
        },
    ]
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": events}, NOW))
    for online, when in [(True, NOW - timedelta(days=5)), (False, NOW - timedelta(hours=50))]:
        repo.upsert_record(
            Record(
                "network",
                "presence_change",
                f"{PHONE}@{when}",
                {"mac": PHONE, "online": online},
                when,
            )
        )
    session.flush()
    out = away_windows(repo, settings, FixedClock(NOW))
    assert [(w.source, w.start.date().isoformat()) for w in out] == [
        ("presence", (NOW - timedelta(hours=50)).date().isoformat()),
        ("calendar", "2026-12-09"),
    ]
    assert out[0].end == NOW
