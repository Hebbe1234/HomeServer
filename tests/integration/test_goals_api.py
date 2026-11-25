from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
GOAL = {
    "name": "Read",
    "metric": "manual",
    "target": 12,
    "unit": "books",
    "period_start": "2027-01-01",
    "period_end": "2027-12-31",
}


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


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


async def test_create_list_entry_and_archive_flow(app: FastAPI) -> None:
    created = await call(app, "POST", "/goals", json=GOAL)
    assert created.status_code == 201
    goal = created.json()
    assert goal["name"] == "Read" and goal["archived"] is False

    entry = await call(app, "POST", f"/goals/{goal['id']}/entries", json={"amount": 2, "note": "x"})
    assert entry.status_code == 201
    assert entry.json()["entry_date"] == "2026-11-25"
    assert entry.json()["amount"] == 2

    assert [g["id"] for g in (await call(app, "GET", "/goals")).json()] == [goal["id"]]
    assert (await call(app, "DELETE", f"/goals/{goal['id']}")).status_code == 204
    assert (await call(app, "GET", "/goals")).json() == []


@pytest.mark.parametrize(
    "patch",
    [
        {"metric": "bogus"},
        {"target": 0},
        {"target": -3},
        {"period_end": "2027-01-01"},
        {"period_end": "2026-01-01"},
        {"name": ""},
        {"period_start": "nonsense"},
    ],
)
async def test_invalid_goals_give_422(app: FastAPI, patch: dict[str, object]) -> None:
    resp = await call(app, "POST", "/goals", json={**GOAL, **patch})
    assert resp.status_code == 422
    assert (await call(app, "GET", "/goals")).json() == []


async def test_entries_only_on_manual_goals_and_known_ids(app: FastAPI) -> None:
    films = (await call(app, "POST", "/goals", json={**GOAL, "metric": "films_watched"})).json()

    on_films = await call(app, "POST", f"/goals/{films['id']}/entries", json={"amount": 1})
    unknown = await call(app, "POST", "/goals/99999/entries", json={"amount": 1})
    missing = await call(app, "DELETE", "/goals/99999")

    assert on_films.status_code == 422
    assert unknown.status_code == 404
    assert missing.status_code == 404
