from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)  # 07:00 local


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _seed(session: Session, daylight_hours: float = 7.2, busy: bool = False) -> None:
    repo = Repository(session)
    hours = [
        {
            "time": (NOW.replace(minute=0) + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00"),
            "pct": 30 + 5 * i,
        }
        for i in range(10)
    ]
    daily = [
        {
            "date": "2026-12-01",
            "sunrise": "2026-12-01T07:33:00+00:00",
            "sunset": "2026-12-01T14:44:00+00:00",
            "daylight_seconds": daylight_hours * 3600,
        }
    ]
    payload = {"temperature_c": 2.0, "wind_kmh": 5.0, "weather_code": 0}
    repo.upsert_record(
        Record("weather", "current", "c", {**payload, "cloud_hours": hours, "daily": daily}, NOW)
    )
    if busy:
        ev = {
            "id": "e1",
            "summary": "Work",
            "start": "2026-12-01T07:00:00+00:00",
            "end": "2026-12-01T15:00:00+00:00",
            "all_day": False,
        }
        repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [ev]}, NOW))


async def _get(app: FastAPI) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get("/light")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


async def test_light_names_the_best_slot_on_a_short_day(
    database_url: str, session: Session
) -> None:
    _seed(session)
    body = await _get(_app(database_url, session))
    assert body["status"] == "slot"
    assert body["text"] == "Best light: 08:33-09:00, 35% cloud, 27 free minutes"
    assert body["cloud_pct"] == 35


async def test_light_is_silent_on_a_long_day(database_url: str, session: Session) -> None:
    _seed(session, daylight_hours=10)
    body = await _get(_app(database_url, session))
    assert body["status"] == "long_daylight"
    assert body["text"] is None


async def test_light_says_no_free_daylight_when_the_day_is_booked(
    database_url: str, session: Session
) -> None:
    _seed(session, busy=True)
    body = await _get(_app(database_url, session))
    assert body["status"] == "no_slot"
    assert body["text"] == "No free daylight today"
    assert body["starts_at"] is None


async def test_light_is_unknown_without_weather(database_url: str, session: Session) -> None:
    body = await _get(_app(database_url, session))
    assert body["status"] == "unknown"
