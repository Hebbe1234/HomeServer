from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_lumps
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 2, 20, 12, 0, tzinfo=UTC)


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


def tx(d: str, amount: float, cat: str) -> Record:
    payload = {
        "id": f"{d}-{cat}",
        "date": d,
        "amount": amount,
        "category_id": cat,
        "category_name": cat,
        "deleted": False,
        "splits": [],
    }
    return Record("ynab", "transaction", f"{d}-{cat}", payload, NOW)


def seed(session: Session, start: tuple[int, int] = (2024, 3)) -> None:
    repo = Repository(session)
    y, m = start
    while (y, m) <= (2026, 2):
        repo.upsert_record(tx(f"{y}-{m:02d}-01", -9500, "Rent"))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    repo.upsert_record(tx("2024-03-14", -2400, "Insurance"))
    repo.upsert_record(tx("2025-03-16", -2520, "Insurance"))
    repo.upsert_record(tx("2024-08-20", -3600, "Car tax"))
    repo.upsert_record(tx("2025-08-22", -3600, "Car tax"))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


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


def test_query_projects_with_evidence(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    r = get_lumps(Repository(session), settings, clock)

    assert r.state == "ok" and r.reason is None
    by = {m.month: m for m in r.months}
    march = by["2026-03"]
    assert march.expected == 2520
    assert [(c.category, c.expected, c.evidence_dates) for c in march.categories] == [
        ("Insurance", 2520, [date(2025, 3, 16)])
    ]
    assert by["2026-08"].categories[0].category == "Car tax"
    assert r.set_aside_per_month == 600
    assert "2026-08" in r.summary


def test_query_no_data_and_insufficient_history(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    empty = get_lumps(Repository(session), settings, clock)
    assert empty.state == "no_data" and empty.reason and empty.months == []

    Repository(session).upsert_record(tx("2025-12-01", -9500, "Rent"))
    session.flush()
    short = get_lumps(Repository(session), settings, clock)
    assert short.state == "insufficient_history" and short.reason and short.months == []


async def test_rest_and_mcp_return_the_same_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/budget/lumps")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ok" and body["months"][0]["month"] == "2026-03"

    async with connect(app) as client:
        result = await client.call_tool("get_lumps", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert result.is_error is False
    assert result.structured_content == body
    tool = tools["get_lumps"]
    assert tool.annotations is not None and tool.annotations.read_only_hint is True


async def test_output_has_no_payees_or_memos(app: FastAPI, session: Session) -> None:
    seed(session)
    keys: set[str] = set()

    def walk(x: object) -> None:
        if isinstance(x, dict):
            keys.update(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk((await get(app, "/budget/lumps")).json())
    assert not keys & {"payee", "payee_name", "memo", "account"}


async def test_rest_empty_state(app: FastAPI) -> None:
    response = await get(app, "/budget/lumps")
    assert response.status_code == 200
    assert response.json()["state"] == "no_data" and response.json()["months"] == []
