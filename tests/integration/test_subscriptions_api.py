from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_subscriptions
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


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


def sub(payee: str, amount: float, next_charge: str, history: list[dict[str, object]]) -> Record:
    payload = {
        "payee": payee,
        "cadence": "monthly",
        "amount": amount,
        "last_charge": "2026-10-28",
        "next_charge": next_charge,
        "price_history": history,
    }
    return Record("ynab", "subscription", payee.casefold(), payload, NOW)


def seed(session: Session) -> None:
    repo = Repository(session)
    flat = [{"since": "2026-01-01", "amount": 99.0, "previous": None}]
    rise = [
        {"since": "2026-01-01", "amount": 129.0, "previous": None},
        {"since": "2026-11-10", "amount": 149.0, "previous": 129.0},
    ]
    repo.upsert_record(sub("Netflix", 149.0, "2026-11-28", rise))
    repo.upsert_record(sub("Letterboxd Pro", 99.0, "2026-12-03", flat))
    repo.upsert_record(sub("Jellyfin Host", 50.0, "2026-12-05", flat))
    repo.upsert_record(
        Record("letterboxd", "film_watch", "w1", {"title": "X"}, NOW - timedelta(days=90))
    )
    repo.upsert_record(
        Record("jellyfin", "film", "j1", {"last_played": "2026-11-20T20:00:00+00:00"}, NOW)
    )
    repo.mark_success("ynab", NOW)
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


def test_query_joins_usage_and_flags_price_changes(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    r = get_subscriptions(Repository(session), settings, clock)

    by = {i.payee: i for i in r.items}
    assert [i.payee for i in r.items] == ["Netflix", "Letterboxd Pro", "Jellyfin Host"]
    assert by["Netflix"].price_changed and by["Netflix"].previous_amount == 129.0
    assert by["Netflix"].last_used == "unknown" and by["Netflix"].unused_days is None
    assert by["Letterboxd Pro"].last_used == "2026-08-27"
    assert by["Letterboxd Pro"].unused_days == 90 and by["Letterboxd Pro"].not_used_in_60_days
    assert by["Letterboxd Pro"].price_changed is False
    assert by["Jellyfin Host"].last_used == "2026-11-20" and by["Jellyfin Host"].unused_days is None
    assert r.monthly_total == 298.0
    assert r.line == "3 subscriptions cost about 298 kr a month."
    assert r.stale is False and r.as_of == NOW


def test_query_ignores_records_from_old_runs_and_handles_empty(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    empty = get_subscriptions(Repository(session), settings, clock)
    assert empty.items == [] and empty.line is None and empty.stale is True

    old = sub("Gone", 10.0, "2026-12-01", [])
    Repository(session).upsert_record(
        Record("ynab", "subscription", "gone", old.payload, NOW - timedelta(days=5))
    )
    session.flush()
    assert get_subscriptions(Repository(session), settings, clock).items == []


async def test_rest_and_mcp_return_the_same_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/subscriptions")
    assert response.status_code == 200
    body = response.json()
    assert body["items"][0]["payee"] == "Netflix" and body["monthly_total"] == 298.0

    async with connect(app) as client:
        result = await client.call_tool("get_subscriptions", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert result.is_error is False
    assert result.structured_content == body
    tool = tools["get_subscriptions"]
    assert tool.annotations is not None and tool.annotations.read_only_hint is True
    assert tool.description is not None and "Payee names are" in tool.description


async def test_rest_empty_state(app: FastAPI) -> None:
    body = (await get(app, "/subscriptions")).json()
    assert body["items"] == [] and body["line"] is None and body["monthly_total"] == 0
