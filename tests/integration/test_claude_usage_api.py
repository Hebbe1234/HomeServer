from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 15, 30, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def snap(session: Session, hour: datetime, model: str, project: str, out: int) -> None:
    Repository(session).upsert_record(
        Record(
            "claude_usage",
            "usage_hour",
            f"{hour:%Y-%m-%dT%H}|{model}|{project}",
            {
                "hour": hour.isoformat(),
                "model": model,
                "project": project,
                "input_tokens": 10,
                "output_tokens": out,
                "cache_read_tokens": 100,
                "cache_write_tokens": 5,
                "message_count": 2,
            },
            hour,
        )
    )


def seed(session: Session) -> None:
    snap(session, datetime(2026, 11, 25, 15, 0, tzinfo=UTC), "claude-opus-4-5", "HomeServer", 1000)
    snap(session, datetime(2026, 11, 24, 9, 0, tzinfo=UTC), "claude-sonnet-4-5", "HomeServer", 500)
    snap(session, datetime(2026, 11, 20, 9, 0, tzinfo=UTC), "mystery", "Other", 70)
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_rest_empty(app: FastAPI) -> None:
    response = await get(app, "/claude-usage")

    assert response.status_code == 200
    body = response.json()
    assert body["granularity"] == "day"
    assert body["totals"]["total_tokens"] == 0
    assert body["by_model"] == []
    assert body["headlines"]["this_hour"]["change_tokens_pct"] is None


async def test_rest_returns_buckets_and_breakdowns(app: FastAPI, session: Session) -> None:
    seed(session)

    body = (await get(app, "/claude-usage")).json()

    assert body["granularity"] == "day"
    assert body["totals"]["total_tokens"] == (115 + 1000) + (115 + 500) + (115 + 70)
    assert body["totals"]["cost_estimated"] is False  # the mystery model has no price
    assert {m["key"] for m in body["by_model"]} == {
        "claude-opus-4-5",
        "claude-sonnet-4-5",
        "mystery",
    }
    assert body["headlines"]["this_hour"]["tokens"] == 1115
    assert "estimated_cost_usd" in body["buckets"][0]


async def test_rest_granularity_and_range(app: FastAPI, session: Session) -> None:
    seed(session)

    body = (
        await get(
            app, "/claude-usage?granularity=hour&from=2026-11-25T12:00:00Z&to=2026-11-25T16:00:00Z"
        )
    ).json()
    assert body["granularity"] == "hour"
    assert len(body["buckets"]) == 4
    assert body["totals"]["total_tokens"] == 1115

    auto = (
        await get(app, "/claude-usage?from=2026-11-25T00:00:00Z&to=2026-11-26T00:00:00Z")
    ).json()
    assert auto["granularity"] == "hour"


async def test_rest_rejects_bad_input(app: FastAPI) -> None:
    assert (await get(app, "/claude-usage?granularity=year")).status_code == 422
    assert (
        await get(app, "/claude-usage?from=2026-11-25T00:00:00Z&to=2026-11-24T00:00:00Z")
    ).status_code == 422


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
    seed(session)
    query = "granularity=week&from=2026-10-01T00:00:00Z&to=2026-11-26T00:00:00Z"
    rest = (await get(app, f"/claude-usage?{query}")).json()

    async with connect(app) as client:
        result = await client.call_tool(
            "get_claude_usage",
            {"granularity": "week", "start": "2026-10-01T00:00:00Z", "end": "2026-11-26T00:00:00Z"},
        )

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_default_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest = (await get(app, "/claude-usage")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_claude_usage", {})

    assert result.structured_content == rest


async def test_mcp_rejects_bad_granularity(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_claude_usage", {"granularity": "year"})

    assert result.is_error is True


async def test_mcp_tool_is_read_only(app: FastAPI) -> None:
    async with connect(app) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert tools["get_claude_usage"].annotations is not None
    assert tools["get_claude_usage"].annotations.read_only_hint is True
