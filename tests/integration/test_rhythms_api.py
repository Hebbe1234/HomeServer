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

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _store_haircuts(session: Session) -> None:
    repo = Repository(session)
    for n in range(4):
        at = NOW - timedelta(days=60 + 42 * n)
        event = {"id": f"h{n}", "summary": "Haircut", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"h{n}@{at.isoformat()}", event, at))
    session.flush()


async def test_overdue_endpoint_lists_the_haircut(app: FastAPI, session: Session) -> None:
    _store_haircuts(session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        response = await http.get("/rhythms/overdue")
    assert response.status_code == 200
    [item] = response.json()["rhythms"]
    assert item["title"] == "Haircut"
    assert item["typical_days"] == 42
    assert item["overdue_ratio"] == pytest.approx(1.43, abs=0.01)
    assert item["source"] == "calendar"


async def test_overdue_endpoint_is_empty_without_history(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        response = await http.get("/rhythms/overdue")
    assert response.json() == {"rhythms": []}
