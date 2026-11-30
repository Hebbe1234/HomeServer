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

NOW = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _seed(session: Session, kp: float, cloud: float, event: bool = False) -> None:
    repo = Repository(session)
    slot = NOW - timedelta(hours=3)
    for i in range(8):
        t = slot + timedelta(hours=3 * i)
        repo.upsert_record(Record("space_weather", "kp", t.isoformat(), {"kp": kp}, t))
    hours = [
        {"time": (NOW.replace(minute=0) + timedelta(hours=i)).isoformat(), "pct": cloud}
        for i in range(30)
    ]
    repo.upsert_record(
        Record(
            "weather",
            "current",
            NOW.isoformat(),
            {"cloud_hours": hours, "temperature_c": 2.0, "wind_kmh": 5.0, "weather_code": 0},
            NOW,
        )
    )
    if event:
        ev = {
            "id": "e1",
            "summary": "Dinner",
            "start": (NOW + timedelta(hours=1)).isoformat(),
            "end": (NOW + timedelta(hours=3)).isoformat(),
            "all_day": False,
        }
        repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [ev]}, NOW))
    session.flush()


async def get(database_url: str, session: Session) -> object:
    app = _app(database_url, session)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/sky-tonight")
    app.state.engine.dispose()
    assert response.status_code == 200
    return response.json()


async def test_null_when_nothing_to_show(database_url: str, session: Session) -> None:
    assert await get(database_url, session) is None


async def test_aurora_line_when_kp_high_and_clear(database_url: str, session: Session) -> None:
    _seed(session, kp=6, cloud=10)
    body: dict[str, object] = await get(database_url, session)  # type: ignore[assignment]
    assert body["kind"] == "aurora"
    assert body["max_kp"] == 6
    assert body["free"] is True


async def test_busy_calendar_marks_not_free(database_url: str, session: Session) -> None:
    _seed(session, kp=6, cloud=10, event=True)
    body: dict[str, object] = await get(database_url, session)  # type: ignore[assignment]
    assert body["free"] is False


async def test_cloudy_gives_null(database_url: str, session: Session) -> None:
    _seed(session, kp=6, cloud=90)
    assert await get(database_url, session) is None


async def _brief_text(database_url: str, session: Session) -> str:
    app = _app(database_url, session)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/brief")
    app.state.engine.dispose()
    assert response.status_code == 200
    return str(response.json()["text"])


async def test_brief_has_sky_line_once_when_present(database_url: str, session: Session) -> None:
    _seed(session, kp=6, cloud=10)
    text = await _brief_text(database_url, session)
    assert sum(1 for line in text.splitlines() if line.startswith("Aurora chance tonight")) == 1


async def test_brief_unchanged_when_sky_null(database_url: str, session: Session) -> None:
    text = await _brief_text(database_url, session)
    assert "tonight" not in text
