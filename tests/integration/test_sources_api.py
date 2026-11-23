from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import run_source
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.repo import Repository

URL = "https://api.open-meteo.com/v1/forecast"
T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def source(settings: Settings) -> WeatherSource:
    return WeatherSource(
        settings.home_lat,
        settings.home_lon,
        settings.weather_interval_minutes,
        settings.weather_max_age_minutes,
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get_sources(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/sources")


def ok_payload() -> dict[str, object]:
    return {
        "current": {
            "time": "2026-11-22T10:00",
            "temperature_2m": 7.4,
            "weather_code": 3,
            "wind_speed_10m": 12.6,
        }
    }


async def test_sources_lists_registered_source_that_never_ran(app: FastAPI) -> None:
    response = await get_sources(app)

    assert response.status_code == 200
    assert response.json() == [
        {
            "source": "weather",
            "last_success": None,
            "last_error": None,
            "last_attempt": None,
            "stale": True,
        }
    ]


async def test_sources_shows_fresh_success(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=ok_payload())
        await run_source(source, Repository(session), clock)

    [entry] = (await get_sources(app)).json()

    assert entry["last_success"] == "2026-11-22T10:00:00Z"
    assert entry["last_attempt"] == "2026-11-22T10:00:00Z"
    assert entry["stale"] is False
    assert entry["last_error"] is None


async def test_sources_shows_stale_and_failing_source(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=ok_payload())
        await run_source(source, Repository(session), clock)
        clock.advance(timedelta(hours=2))
        respx.get(URL).respond(status_code=503)
        await run_source(source, Repository(session), clock)

    [entry] = (await get_sources(app)).json()

    assert entry["stale"] is True
    assert "503" in entry["last_error"]
    assert entry["last_success"] == "2026-11-22T10:00:00Z"
    assert entry["last_attempt"] == "2026-11-22T12:00:00Z"


async def test_sources_omits_unregistered_source_status(app: FastAPI, session: Session) -> None:
    Repository(session).mark_success("ghost", T0)

    names = [e["source"] for e in (await get_sources(app)).json()]

    assert names == ["weather"]
