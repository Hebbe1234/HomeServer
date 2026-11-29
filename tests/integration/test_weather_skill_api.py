from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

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

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
START = date(2026, 10, 1)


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


def _hours(day: date, temp: float) -> list[dict[str, Any]]:
    return [
        {"time": f"{day.isoformat()}T{h:02d}:00", "temp_c": temp, "precip_mm": 0.0, "wind_kmh": 5.0}
        for h in range(24)
    ]


def seed(session: Session, days: int) -> None:
    repo = Repository(session)
    for i in range(days):
        day = START + timedelta(days=i)
        at = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
        repo.upsert_record(
            Record(
                "weather_forecast",
                "observed_hours",
                day.isoformat(),
                {"day": day.isoformat(), "hours": _hours(day, 10.0)},
                at,
            )
        )
        for model, offset in (("dmi_seamless", 1.0), ("ecmwf_ifs025", 2.0)):
            repo.upsert_record(
                Record(
                    "weather_forecast",
                    "forecast_snapshot",
                    f"{model}-{day.isoformat()}",
                    {"day": day.isoformat(), "model": model, "hours": _hours(day, 10 + offset)},
                    at,
                )
            )
    session.flush()


async def test_rest_skill_with_enough_data(app: FastAPI, session: Session) -> None:
    seed(session, 21)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        body = (await client.get("/weather/skill")).json()
    assert body["enough_data"] is True and body["days"] == 21
    temp = next(v for v in body["variables"] if v["variable"] == "temperature")
    assert temp["best"] == ["dmi_seamless"] and temp["tie"] is False
    assert temp["scores"] == {"dmi_seamless": 1.0, "ecmwf_ifs025": 2.0}
    wind = next(v for v in body["variables"] if v["variable"] == "wind")
    assert wind["tie"] is True and len(wind["best"]) == 2


async def test_rest_skill_not_enough_data_yet(app: FastAPI, session: Session) -> None:
    seed(session, 5)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        resp = await client.get("/weather/skill")
    body = resp.json()
    assert resp.status_code == 200
    assert body["enough_data"] is False and body["days"] == 5
    assert "not enough data yet" in body["message"]
    assert all(v["best"] == [] for v in body["variables"])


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


async def test_mcp_get_forecast_skill(app: FastAPI, session: Session) -> None:
    seed(session, 21)
    async with connect(app) as client:
        result = await client.call_tool("get_forecast_skill", {})
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["enough_data"] is True
    assert result.structured_content["models"] == ["dmi_seamless", "ecmwf_ifs025"]


async def test_mcp_get_forecast_skill_without_data(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_forecast_skill", {})
    assert result.structured_content is not None
    assert result.structured_content["enough_data"] is False


async def test_rest_skill_includes_best_days(app: FastAPI, session: Session) -> None:
    seed(session, 21)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        body = (await client.get("/weather/skill")).json()
    temp = next(v for v in body["variables"] if v["variable"] == "temperature")
    assert temp["best_days"] == {"dmi_seamless": 21, "ecmwf_ifs025": 0}
