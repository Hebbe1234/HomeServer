from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import run_source
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.models import RecordRow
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


def payload(time: str = "2026-11-22T10:00", temp: float = 7.4) -> dict[str, Any]:
    return {
        "current": {
            "time": time,
            "temperature_2m": temp,
            "weather_code": 3,
            "wind_speed_10m": 12.6,
        }
    }


def weather_rows(session: Session) -> int:
    stmt = select(func.count()).select_from(RecordRow).where(RecordRow.source == "weather")
    return session.scalar(stmt) or 0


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
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get_current(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/weather/current")


async def test_current_weather_404_when_empty(app: FastAPI) -> None:
    response = await get_current(app)

    assert response.status_code == 404
    assert response.json() == {"detail": "no weather data yet"}


async def test_current_weather_returns_latest_with_as_of(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    repo = Repository(session)
    with respx.mock:
        respx.get(URL).respond(json=payload("2026-11-22T09:00", temp=5.0))
        await run_source(source, repo, clock)
        respx.get(URL).respond(json=payload("2026-11-22T10:00", temp=7.4))
        await run_source(source, repo, clock)

    response = await get_current(app)

    assert response.status_code == 200
    assert response.json() == {
        "temperature_c": 7.4,
        "wind_kmh": 12.6,
        "weather_code": 3,
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }


async def test_current_weather_marked_stale_after_max_age(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=payload())
        await run_source(source, Repository(session), clock)

    clock.advance(timedelta(minutes=46 - 5))  # now exactly 46 minutes after as_of
    response = await get_current(app)

    assert response.status_code == 200
    assert response.json()["stale"] is True


async def test_not_stale_exactly_at_max_age(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=payload())
        await run_source(source, Repository(session), clock)

    clock.advance(timedelta(minutes=45 - 5))
    assert (await get_current(app)).json()["stale"] is False


async def test_failed_fetch_still_serves_old_data_and_stale(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    repo = Repository(session)
    with respx.mock:
        respx.get(URL).respond(json=payload())
        await run_source(source, repo, clock)

        clock.advance(timedelta(minutes=60))
        respx.get(URL).respond(status_code=503)
        await run_source(source, repo, clock)

    status = repo.get_status("weather")
    assert status is not None
    assert status.last_error is not None
    assert "503" in status.last_error

    response = await get_current(app)
    assert response.status_code == 200
    assert response.json()["temperature_c"] == 7.4
    assert response.json()["stale"] is True


async def test_timeout_is_recorded_in_source_status(
    session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    repo = Repository(session)
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ConnectTimeout("timed out"))
        await run_source(source, repo, clock)

    status = repo.get_status("weather")
    assert status is not None
    assert status.last_error
    assert status.last_success is None
    assert weather_rows(session) == 0


async def test_payload_missing_fields_fails_loudly_and_stores_nothing(
    session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    bad = payload()
    del bad["current"]["temperature_2m"]
    repo = Repository(session)
    with respx.mock:
        respx.get(URL).respond(json=bad)
        await run_source(source, repo, clock)

    status = repo.get_status("weather")
    assert status is not None
    assert status.last_error is not None
    assert "temperature_2m" in status.last_error
    assert status.last_success is None
    assert weather_rows(session) == 0
