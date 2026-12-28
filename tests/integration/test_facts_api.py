from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.facts import FACTS, FACTS_BY_KEY
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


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


async def call(app: FastAPI, method: str, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url)


def test_repo_confirm_upserts(session: Session) -> None:
    repo = Repository(session)
    repo.confirm_fact("timezone", NOW - timedelta(days=5))
    repo.confirm_fact("timezone", NOW)
    repo.confirm_fact("home_location", NOW - timedelta(days=1))
    assert repo.list_fact_confirmations() == {
        "timezone": NOW,
        "home_location": NOW - timedelta(days=1),
    }


async def test_get_facts_all_due_when_never_confirmed(app: FastAPI) -> None:
    body = (await call(app, "GET", "/facts")).json()
    assert len(body["facts"]) == len(FACTS)
    assert body["due_count"] == len(FACTS)
    assert all(f["due"] and f["last_confirmed_at"] is None for f in body["facts"])


async def test_confirm_resets_the_clock(app: FastAPI) -> None:
    resp = await call(app, "POST", "/facts/timezone/confirm")
    assert resp.status_code == 200
    assert resp.json() == {"key": "timezone", "confirmed_at": NOW.isoformat()}
    body = (await call(app, "GET", "/facts")).json()
    tz = next(f for f in body["facts"] if f["key"] == "timezone")
    assert tz["due"] is False
    assert tz["last_confirmed_at"] == NOW.isoformat()
    interval = FACTS_BY_KEY["timezone"].review_interval_days
    assert tz["due_at"] == (NOW + timedelta(days=interval)).isoformat()
    assert body["due_count"] == len(FACTS) - 1


async def test_confirm_unknown_key_is_404(app: FastAPI) -> None:
    assert (await call(app, "POST", "/facts/nope/confirm")).status_code == 404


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


async def test_mcp_get_facts(app: FastAPI, session: Session) -> None:
    Repository(session).confirm_fact("timezone", NOW)
    async with connect(app) as client:
        result = await client.call_tool("get_facts", {})
    assert result.is_error is False
    assert result.structured_content is not None
    facts = result.structured_content["facts"]
    assert len(facts) == len(FACTS)
    assert next(f for f in facts if f["key"] == "timezone")["due"] is False
    assert result.structured_content["due_count"] == len(FACTS) - 1


def test_migration_creates_and_drops_fact_confirmation(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("fact_confirmation")}
    assert {"key", "confirmed_at"} <= cols
    try:
        command.downgrade(config, "0047")
        assert "fact_confirmation" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "fact_confirmation" in inspect(engine).get_table_names()


async def test_get_facts_includes_current_values(app: FastAPI) -> None:
    body = (await call(app, "GET", "/facts")).json()
    by_key = {f["key"]: f for f in body["facts"]}
    assert by_key["home_location"]["values"] == ["home_lat: 55.68", "home_lon: 12.57"]
    assert by_key["timezone"]["values"] == ["timezone: Europe/Copenhagen"]
