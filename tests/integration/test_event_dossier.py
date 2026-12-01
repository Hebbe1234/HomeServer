from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.queries import get_event_dossier
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def test_dossier_gathers_history_people_and_forecast(database_url: str, session: Session) -> None:
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    repo = Repository(session)
    event = {
        "id": "e1",
        "summary": "Dinner Jonas",
        "start": "2026-12-02T18:00:00+01:00",
        "end": "2026-12-02T20:00:00+01:00",
        "all_day": False,
    }
    past = {
        **event,
        "id": "h1",
        "start": "2026-10-01T18:00:00+02:00",
        "end": "2026-10-01T21:00:00+02:00",
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, NOW))
    repo.upsert_record(Record("gcal", "event_history", "h1@x", past, NOW - timedelta(days=60)))
    hours = [
        {
            "time": (NOW + timedelta(hours=i)).replace(tzinfo=None).isoformat(timespec="minutes"),
            "temp_c": 2.0,
            "precip_mm": 0.0,
            "wind_kmh": 9.0,
        }
        for i in range(48)
    ]
    repo.upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            "best_match-2026-12-01",
            {"model": "best_match", "day": "2026-12-01", "hours": hours},
            NOW,
        )
    )
    repo.add_person("Jonas", 12, 20, 1990, None, NOW)
    session.flush()

    dossier = get_event_dossier(repo, settings, FixedClock(NOW), "e1")

    assert dossier is not None
    assert dossier.previous is not None and dossier.previous.count == 1
    assert dossier.previous.typical_minutes == 180
    assert dossier.birthday is not None and dossier.birthday.days_after_event == 18
    assert dossier.weather is not None and dossier.weather.temp_c == 2.0


def test_unknown_event_id_gives_none(database_url: str, session: Session) -> None:
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    assert get_event_dossier(Repository(session), settings, FixedClock(NOW), "nope") is None
