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
PRED = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 13}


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


async def test_create_list_vocabulary_and_cancel(app: FastAPI) -> None:
    created = await call(app, "POST", "/tripwires", json={"text": "cheap", "predicate": PRED})
    assert created.status_code == 201
    tw = created.json()
    assert tw["text"] == "cheap" and tw["fired_at"] is None and tw["rearm"] is False

    assert [x["id"] for x in (await call(app, "GET", "/tripwires")).json()] == [tw["id"]]
    assert (await call(app, "GET", "/tripwires?state=fired")).json() == []
    assert (await call(app, "GET", "/tripwires?state=bogus")).status_code == 422
    vocab = (await call(app, "GET", "/tripwires/vocabulary")).json()
    assert "fuel" in vocab["sources"] and "<" in vocab["comparators"]

    assert (await call(app, "DELETE", f"/tripwires/{tw['id']}")).status_code == 204
    assert (await call(app, "DELETE", f"/tripwires/{tw['id']}")).status_code == 404
    assert (await call(app, "GET", "/tripwires")).json() == []


async def test_bad_predicate_is_422_naming_allowed_values(app: FastAPI) -> None:
    resp = await call(
        app, "POST", "/tripwires", json={"text": "x", "predicate": {**PRED, "source": "nope"}}
    )
    assert resp.status_code == 422
    assert "fuel" in resp.json()["detail"]
    blank = await call(app, "POST", "/tripwires", json={"text": " ", "predicate": PRED})
    assert blank.status_code == 422
