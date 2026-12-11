from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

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
    app.state.registry._sources.clear()  # no source ran here, so none may count as stale
    yield app
    app.state.engine.dispose()


class NeverRan:
    name = "todoist"
    interval_minutes = 15
    max_age_minutes = 45


def metrics(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "disks": [{"path": "/", "total_bytes": 100, "used_bytes": 40, "free_bytes": 60}],
        "memory": {"total_bytes": 100, "available_bytes": 50},
        "load": {"load1": 0.01, "load5": 0.01, "load15": 0.01},
        "database_size_bytes": 1,
        "backup_age_minutes": 60.0,
    }
    base.update(over)
    return base


def seed(session: Session, payload: dict[str, Any]) -> None:
    Repository(session).upsert_record(
        Record("server", "metrics", "x", payload, NOW - timedelta(minutes=1))
    )
    session.commit()


async def get(app: FastAPI) -> dict[str, Any]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/pet")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


async def test_no_metrics_is_unknown(app: FastAPI) -> None:
    body = await get(app)
    assert body["mood"] == "unknown"
    assert body["as_of"].startswith("2026-11-22T10:00")
    assert [m["ok"] for m in body["meters"]] == [None] * 4


async def test_missing_backup_is_hungry(app: FastAPI, session: Session) -> None:
    payload = metrics()
    del payload["backup_age_minutes"]
    seed(session, payload)
    body = await get(app)
    assert body["mood"] == "hungry"
    assert body["cause"].startswith("hungry: no backup found")


async def test_old_backup_names_the_age(app: FastAPI, session: Session) -> None:
    seed(session, metrics(backup_age_minutes=3 * 24 * 60.0))
    body = await get(app)
    assert body["cause"].startswith("hungry: backup 3 days old")


async def test_healthy_is_happy(app: FastAPI, session: Session) -> None:
    seed(session, metrics())
    body = await get(app)
    assert body["mood"] == "happy" and body["cause"] is None
    assert [m["ok"] for m in body["meters"]] == [True] * 4


async def test_stale_source_is_unwell_and_beats_hungry(app: FastAPI, session: Session) -> None:
    seed(session, metrics(backup_age_minutes=72 * 60.0))
    app.state.registry.register(NeverRan())  # no status row, so it is stale
    body = await get(app)
    assert body["mood"] == "unwell"
    assert body["cause"].startswith("unwell: stale source: todoist")
    assert "also hungry (backup 3 days old)" in body["cause"]
    well = next(m for m in body["meters"] if m["name"] == "well")
    assert well["ok"] is False
