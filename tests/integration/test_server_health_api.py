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

NOW = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/server/health")


async def test_no_data_is_warn_not_404(app: FastAPI) -> None:
    response = await get(app)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "warn"
    assert body["metrics"] is None and body["as_of"] is None
    assert "no metrics yet" in [p["message"] for p in body["problems"]]


async def test_critical_disk_is_reported(app: FastAPI, session: Session) -> None:
    payload = {
        "disks": [{"path": "/", "total_bytes": 100, "used_bytes": 96, "free_bytes": 4}],
        "memory": {"total_bytes": 100, "available_bytes": 50},
        "load": {"load1": 0.1, "load5": 0.1, "load15": 0.1},
        "database_size_bytes": 1,
        "backup_age_minutes": 10.0,
    }
    Repository(session).upsert_record(
        Record("server", "metrics", "x", payload, NOW - timedelta(minutes=1))
    )
    session.flush()

    body = (await get(app)).json()

    assert body["status"] == "critical"
    assert body["stale"] is False
    assert {"check": "disk:/", "level": "critical", "message": "Disk / 96% full"} in body[
        "problems"
    ]
    assert body["metrics"]["database_size_bytes"] == 1


async def test_runway_endpoint_and_health_embed(app: FastAPI, session: Session) -> None:
    payload = {
        "disks": [{"path": "/", "total_bytes": 100, "used_bytes": 50, "free_bytes": 50}],
        "backup_age_minutes": 1440.0,
    }
    Repository(session).upsert_record(Record("server", "metrics", "m1", payload, NOW))
    session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        runway_body = (await client.get("/runway")).json()
        health_body = (await client.get("/server/health")).json()

    by_name = {i["name"]: i for i in runway_body}
    assert by_name["backup"]["days_left"] == 2.0
    assert by_name["backup"]["urgent"] is False
    assert by_name["certificate"]["urgent"] is False
    assert by_name["certificate"]["days_left"] is None
    assert by_name["certificate"]["reason"] == "no HTTPS name configured"
    assert runway_body[0]["name"] == "backup"
    assert health_body["runway"] == runway_body
