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
from homeserver.queries import get_budget_summary
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)  # day 15 of 30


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


def put(session: Session, kind: str, ext: str, payload: dict[str, object], at: datetime) -> None:
    Repository(session).upsert_record(Record("ynab", kind, ext, payload, at))


def cat(
    session: Session, id_: str, group: str, name: str, b: float, a: float, bal: float, at: datetime
) -> None:
    payload = {
        "id": id_,
        "group": group,
        "name": name,
        "budgeted": b,
        "activity": a,
        "balance": bal,
        "month": "2026-11-01",
    }
    put(session, "category", f"2026-11-01:{id_}", payload, at)


def seed(session: Session) -> None:
    at = NOW - timedelta(minutes=10)
    put(session, "budget", "settings", {"currency": "DKK"}, at)
    cat(session, "c1", "Bills", "Rent", 5000.0, -4500.0, 500.0, at)
    cat(session, "c2", "Bills", "Power", 600.0, -700.0, -100.0, at)
    cat(session, "c3", "Fun", "Games", 1000.0, -100.0, 900.0, at)
    # a category dropped from the latest run must not show up
    cat(session, "c9", "Fun", "Old", 1.0, 0.0, 1.0, NOW - timedelta(days=1))
    for id_, name, kind, bal, closed, deleted in [
        ("a1", "Checking", "checking", 1234.56, False, False),
        ("a2", "Closed", "cash", 0.0, True, False),
        ("a3", "Gone", "cash", 5.0, False, True),
    ]:
        payload = {
            "id": id_,
            "name": name,
            "type": kind,
            "on_budget": True,
            "closed": closed,
            "deleted": deleted,
            "balance": bal,
        }
        put(session, "account", id_, payload, at)
    for id_, day, amount, deleted in [
        ("s1", "2026-11-20", -99.0, False),  # within 14 days
        ("s2", "2026-12-20", -50.0, False),  # too far ahead
        ("s3", "2026-11-18", -10.0, True),  # deleted
        ("s4", "2026-11-14", -10.0, False),  # in the past
    ]:
        payload = {
            "id": id_,
            "date_next": day,
            "frequency": "monthly",
            "amount": amount,
            "category": "Subscriptions",
            "deleted": deleted,
        }
        put(session, "scheduled", id_, payload, at)
    Repository(session).mark_success("ynab", at)
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_empty(settings: Settings, session: Session, clock: FixedClock) -> None:
    result = get_budget_summary(Repository(session), settings, clock)

    assert result.currency is None
    assert result.as_of is None
    assert result.stale is True
    assert result.groups == [] and result.accounts == [] and result.scheduled == []
    assert result.month is None


def test_query_month_progress_groups_accounts_and_scheduled(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    r = get_budget_summary(Repository(session), settings, clock)

    assert r.currency == "DKK"
    assert r.month == "2026-11"
    assert r.stale is False
    assert r.day_of_month == 15 and r.days_in_month == 30
    assert r.month_share == 0.5
    assert r.budgeted == 6600.0 and r.spent == 5300.0
    assert r.spent_share == 0.803
    assert [g.name for g in r.groups] == ["Bills", "Fun"]
    bills = r.groups[0]
    assert (bills.budgeted, bills.activity, bills.remaining) == (5600.0, -5200.0, 400.0)
    assert [(c.name, c.remaining, c.overspent) for c in bills.categories] == [
        ("Rent", 500.0, False),
        ("Power", -100.0, True),
    ]
    assert [(a.name, a.balance) for a in r.accounts] == [("Checking", 1234.56)]
    assert [(s.date, s.amount, s.category) for s in r.scheduled] == [
        ("2026-11-20", -99.0, "Subscriptions")
    ]


def test_query_stale(settings: Settings, session: Session) -> None:
    seed(session)

    r = get_budget_summary(Repository(session), settings, FixedClock(NOW + timedelta(days=1)))

    assert r.stale is True


async def test_rest_and_mcp_match_and_leak_no_transactions(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/budget")
    assert response.status_code == 200
    body = response.json()
    assert body["currency"] == "DKK" and body["spent_share"] == 0.803
    text = response.text.lower()
    assert "payee" not in text and "memo" not in text and "transaction" not in text

    async with connect(app) as client:
        result = await client.call_tool("get_budget_summary", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert result.is_error is False
    assert result.structured_content == body
    assert tools["get_budget_summary"].annotations is not None
    assert tools["get_budget_summary"].annotations.read_only_hint is True
    assert "aggregates only" in (tools["get_budget_summary"].description or "").lower()


async def test_rest_and_mcp_empty(app: FastAPI) -> None:
    body = (await get(app, "/budget")).json()

    assert body["currency"] is None and body["stale"] is True and body["groups"] == []
    async with connect(app) as client:
        result = await client.call_tool("get_budget_summary", {})
    assert result.structured_content == body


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
