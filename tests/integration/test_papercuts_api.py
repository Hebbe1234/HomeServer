from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
CONTEXT = {
    "text": "weather note covers the next task",
    "screen": "day",
    "card": "weather",
    "device_kind": "tablet",
    "build_version": "abc123",
    "events": [{"card": "weather", "kind": "tap", "at": "2026-12-09T11:59:00Z"}],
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


async def test_post_stores_context_and_list_shows_it(app: FastAPI) -> None:
    created = await call(app, "POST", "/papercuts", json=CONTEXT)
    assert created.status_code == 201
    body = created.json()
    assert body["text"] == CONTEXT["text"] and body["card"] == "weather"
    assert body["events"] == CONTEXT["events"] and body["dismissed_at"] is None
    listed = (await call(app, "GET", "/papercuts")).json()
    assert [p["id"] for p in listed] == [body["id"]]
    assert listed[0]["build_version"] == "abc123" and listed[0]["device_kind"] == "tablet"


async def test_empty_text_is_accepted(app: FastAPI) -> None:
    for payload in ({}, {"text": ""}, {"text": "   ", "screen": "day"}):
        resp = await call(app, "POST", "/papercuts", json=payload)
        assert resp.status_code == 201
        assert resp.json()["text"] is None


async def test_validation(app: FastAPI) -> None:
    assert (await call(app, "POST", "/papercuts", json={"text": "x" * 501})).status_code == 422
    too_many = {"events": [{"card": "a", "kind": "tap", "at": "t"}] * 21}
    assert (await call(app, "POST", "/papercuts", json=too_many)).status_code == 422
    assert (await call(app, "POST", "/papercuts", json={"bogus": 1})).status_code == 422


async def test_dismissed_rows_are_hidden(app: FastAPI) -> None:
    first = (await call(app, "POST", "/papercuts", json={"text": "a"})).json()
    second = (await call(app, "POST", "/papercuts", json={"text": "b"})).json()
    assert (await call(app, "POST", f"/papercuts/{first['id']}/dismiss")).status_code == 204
    assert (await call(app, "POST", f"/papercuts/{first['id']}/dismiss")).status_code == 404
    assert (await call(app, "POST", "/papercuts/9999/dismiss")).status_code == 404
    assert [p["id"] for p in (await call(app, "GET", "/papercuts")).json()] == [second["id"]]


def test_migration_creates_and_drops_papercut(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert "papercut" in inspect(engine).get_table_names()
    try:
        command.downgrade(config, "0036")
        assert "papercut" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "papercut" in inspect(engine).get_table_names()
