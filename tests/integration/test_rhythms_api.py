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
    assert response.json() == {"rhythms": [], "notes": []}


async def _call(app: FastAPI, method: str, path: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.request(method, path)


async def test_mute_hides_the_rhythm_everywhere_and_unmute_restores_it(
    app: FastAPI, session: Session
) -> None:
    _store_haircuts(session)
    [item] = (await _call(app, "GET", "/rhythms/overdue")).json()["rhythms"]
    assert item["key"] == "haircut"

    assert (await _call(app, "POST", "/rhythms/haircut/mute")).status_code == 204
    assert (await _call(app, "POST", "/rhythms/haircut/mute")).status_code == 204  # idempotent
    assert (await _call(app, "GET", "/rhythms/overdue")).json() == {"rhythms": [], "notes": []}
    review = (await _call(app, "GET", "/weekly-review")).json()
    assert review["overdue_rhythms"] == []

    assert (await _call(app, "DELETE", "/rhythms/haircut/mute")).status_code == 204
    assert (await _call(app, "DELETE", "/rhythms/haircut/mute")).status_code == 204
    assert len((await _call(app, "GET", "/rhythms/overdue")).json()["rhythms"]) == 1
    review = (await _call(app, "GET", "/weekly-review")).json()
    assert [r["title"] for r in review["overdue_rhythms"]] == ["Haircut"]


async def test_mute_rejects_a_too_long_key(app: FastAPI) -> None:
    response = await _call(app, "POST", f"/rhythms/{'a' * 201}/mute")
    assert response.status_code == 422


async def test_overdue_is_cached_and_mute_unmute_invalidate(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homeserver.api import rhythms as api

    calls = []
    real = api.get_overdue_rhythms

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(api, "get_overdue_rhythms", counting)
    _store_haircuts(session)
    first = (await _call(app, "GET", "/rhythms/overdue")).json()
    assert (await _call(app, "GET", "/rhythms/overdue")).json() == first
    assert len(calls) == 1  # the second request was served from the cache

    await _call(app, "POST", "/rhythms/haircut/mute")
    assert (await _call(app, "GET", "/rhythms/overdue")).json()["rhythms"] == []
    assert len(calls) == 2
    await _call(app, "DELETE", "/rhythms/haircut/mute")
    assert len((await _call(app, "GET", "/rhythms/overdue")).json()["rhythms"]) == 1
    assert len(calls) == 3

    app.state.clock.advance(timedelta(minutes=6))
    await _call(app, "GET", "/rhythms/overdue")
    assert len(calls) == 4  # expired
