from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get_brief(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/brief")


async def test_empty_brief_is_200_not_404(app: FastAPI) -> None:
    response = await get_brief(app)

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == "2026-11-22"
    assert body["weather"] is None
    assert body["events"] == [] and body["tasks_due"] == []
    assert body["text"].startswith("Nothing planned today.")
    assert body["as_of"] == "2026-11-22T10:05:00Z"
    assert "weather" in body["sections_missing"]


async def test_brief_with_only_weather(app: FastAPI, session: Session) -> None:
    Repository(session).upsert_record(
        Record(
            "weather",
            "current",
            T0.isoformat(),
            {"temperature_c": 7.4, "wind_kmh": 12.6, "weather_code": 61},
            T0,
        )
    )
    session.flush()

    response = await get_brief(app)

    assert response.status_code == 200
    body = response.json()
    assert body["weather"] == {"temperature_c": 7.4, "weather_code": 61}
    assert "7 C (high 7, low 7), light rain, wind 13 km/h. Take an umbrella." in body["text"]
    assert "weather" not in body["sections_missing"]
