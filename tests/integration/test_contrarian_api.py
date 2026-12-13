from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.contrarian import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.models import ContrarianPickRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def add(session: Session, month: str = "2026-12", tmdb: int | None = 10) -> ContrarianPickRow:
    return Repository(session).add_contrarian(
        ContrarianPickRow(
            month=month,
            tmdb_id=tmdb,
            title="Hiroshima mon amour" if tmdb else None,
            year=1959,
            poster_path="/p.jpg",
            reason="Du har aldrig set noget fra før 1970.",
            available_on="jellyfin" if tmdb else "none",
            skip_reason=None if tmdb else "backoff",
            created_at=NOW,
        )
    )


async def call(app: FastAPI, method: str, url: str, **kw: Any) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)


async def test_404_without_a_pick(app: FastAPI, session: Session) -> None:
    assert (await call(app, "GET", "/contrarian")).status_code == 404
    add(session, tmdb=None)  # a no-pick month is also "no pick"
    assert (await call(app, "GET", "/contrarian")).status_code == 404


async def test_returns_the_current_month_only(app: FastAPI, session: Session) -> None:
    add(session, "2026-11", tmdb=5)
    add(session)
    body = (await call(app, "GET", "/contrarian")).json()
    assert body["month"] == "2026-12" and body["tmdb_id"] == 10
    assert body["available_on"] == "jellyfin" and body["verdict"] is None


async def test_verdict_is_stored_and_validated(app: FastAPI, session: Session) -> None:
    pick = add(session)
    url = f"/contrarian/{pick.id}/verdict"
    ok = await call(app, "POST", url, json={"verdict": "loved"})
    assert ok.status_code == 200 and ok.json()["verdict"] == "loved"
    assert (await call(app, "GET", "/contrarian")).json()["verdict"] == "loved"
    assert (await call(app, "POST", url, json={"verdict": "meh"})).status_code == 422
    assert (
        await call(app, "POST", "/contrarian/9999/verdict", json={"verdict": "fine"})
    ).status_code == 404
    skip = add(session, "2026-10", tmdb=None)
    resp = await call(app, "POST", f"/contrarian/{skip.id}/verdict", json={"verdict": "fine"})
    assert resp.status_code == 404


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


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    add(session)
    rest = (await call(app, "GET", "/contrarian")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_contrarian_pick", {})
    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_without_a_pick(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_contrarian_pick", {})
    assert result.structured_content is not None
    assert result.structured_content["available"] is False
