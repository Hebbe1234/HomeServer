from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def seed_climate(session: Session) -> None:
    rows: list[tuple[date, float | None, float | None]] = []
    for year in range(1991, 2021):
        for offset in range(-10, 11):
            d = date(year, 12, 4) + timedelta(days=offset)
            rows.append((d, 2.0 + ((year * 7 + offset * 3) % 7) - 3, 0.0))
    Repository(session).upsert_climate_days(rows)
    session.flush()


def seed_forecast(session: Session, today_temp: float, tomorrow_temp: float) -> None:
    hours = []
    for i in range(48):
        at = datetime(2026, 12, 3, 23, 0, tzinfo=UTC) + timedelta(hours=i)  # local midnight
        temp = today_temp if i < 24 else tomorrow_temp
        hours.append(
            {"time": at.strftime("%Y-%m-%dT%H:%M"), "temp_c": temp, "precip_mm": 0, "wind_kmh": 5}
        )
    Repository(session).upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            "best_match-2026-12-04",
            {"day": "2026-12-04", "model": "best_match", "hours": hours},
            NOW - timedelta(hours=1),
        )
    )
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_rest_flags_extreme_day_only(app: FastAPI, session: Session) -> None:
    seed_climate(session)
    seed_forecast(session, today_temp=-9.0, tomorrow_temp=2.0)
    resp = await get(app, "/weather/unusual?days=3")
    assert resp.status_code == 200
    body = resp.json()
    assert [b["day"] for b in body] == ["2026-12-04"]
    assert body[0]["direction"] == "cold"
    assert body[0]["phrase"].startswith("Coldest 4 December since")


async def test_rest_days_limits_range(app: FastAPI, session: Session) -> None:
    seed_climate(session)
    seed_forecast(session, today_temp=2.0, tomorrow_temp=-9.0)
    assert (await get(app, "/weather/unusual?days=1")).json() == []
    assert len((await get(app, "/weather/unusual?days=2")).json()) == 1
    assert (await get(app, "/weather/unusual?days=9")).status_code == 422


async def test_rest_empty_without_data(app: FastAPI) -> None:
    resp = await get(app, "/weather/unusual")
    assert resp.status_code == 200 and resp.json() == []


@asynccontextmanager
async def connect(app: FastAPI) -> AsyncIterator[ClientSession]:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    async with (
        http,
        app.state.mcp.session_manager.run(),
        streamable_http_client("http://localhost/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


async def test_mcp_get_weather_unusual(app: FastAPI, session: Session) -> None:
    seed_climate(session)
    seed_forecast(session, today_temp=-9.0, tomorrow_temp=2.0)
    async with connect(app) as client:
        result = await client.call_tool("get_weather_unusual", {})
    assert result.is_error is False
    assert result.structured_content is not None
    hits = result.structured_content["result"]
    assert len(hits) == 1 and hits[0]["direction"] == "cold"


async def test_mcp_get_weather_unusual_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_weather_unusual", {})
    assert result.is_error is False
    assert result.structured_content == {"result": []}
