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
from homeserver.inflation import month_back
from homeserver.main import create_app
from homeserver.queries import get_personal_inflation
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
MAP = "Food=01;Transport=07;Headline=000000"


def settings_with(database_url: str, mapping: str = MAP) -> Settings:
    return Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, inflation_category_map=mapping
    )


@pytest.fixture
def settings(database_url: str) -> Settings:
    return settings_with(database_url)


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


def seed(session: Session) -> None:
    repo = Repository(session)
    # 13 months of YNAB categories (2025-10 .. 2026-10), last month's allowance higher for Food
    for n in range(13):
        month = month_back("2026-10", n)
        for gid, group, spend, budget in [
            ("f", "Food", -4000.0, 3000.0 if n else 3300.0),
            ("t", "Transport", -3000.0, 2500.0),
            ("x", "Rent", -9000.0, 9000.0),  # not mapped: ignored
        ]:
            payload = {
                "group": group,
                "name": gid,
                "month": f"{month}-01",
                "budgeted": budget,
                "activity": spend,
                "balance": 0.0,
            }
            repo.upsert_record(Record("ynab", "category", f"{month}:{gid}", payload, NOW))
    for n in range(13):
        period = month_back("2026-10", n)
        for group, code, total in [
            ("Food", "01", 0.061),
            ("Transport", "07", 0.018),
            ("Headline", "000000", 0.019),
        ]:
            index = 100 * (1 + total) ** ((12 - n) / 12)
            payload = {"group": group, "code": code, "period": period, "index": index}
            repo.upsert_record(Record("inflation", "pris", f"{code}:{period}", payload, NOW))
    repo.mark_success("inflation", NOW)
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


def test_query_personal_vs_headline(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    r = get_personal_inflation(Repository(session), settings, clock)

    i = r.inflation
    assert i.state == "ok" and i.period == "2026-10"
    assert i.headline_pct == 1.9
    assert i.personal_pct is not None and i.personal_pct > 1.9
    assert i.largest_contributor == "Food"
    assert [c.name for c in i.categories] == ["Food", "Transport"]  # Rent and Headline unweighted
    assert [c.weight for c in i.categories] == [0.571, 0.429]
    food = i.categories[0]
    assert food.allowance_change_pct == 10.0 and food.behind_allowance is False
    assert i.categories[1].allowance_change_pct == 0.0 and i.categories[1].behind_allowance is True
    assert r.stale is False and r.as_of == NOW


def test_empty_states(
    settings: Settings, database_url: str, session: Session, clock: FixedClock
) -> None:
    r = get_personal_inflation(Repository(session), settings, clock)
    assert r.inflation.state == "no_data" and r.stale is True and r.as_of is None

    unmapped = settings_with(database_url, "")
    r = get_personal_inflation(Repository(session), unmapped, clock)
    assert r.inflation.state == "no_mapping" and r.inflation.summary


async def test_rest_and_mcp_match_and_leak_no_payees(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/inflation")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ok" and body["largest_contributor"] == "Food"
    assert "Statistics Denmark" in body["attribution"]
    text = response.text.lower()
    assert "payee" not in text and "memo" not in text

    async with connect(app) as client:
        result = await client.call_tool("get_personal_inflation", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert result.is_error is False
    assert result.structured_content == body
    annotations = tools["get_personal_inflation"].annotations
    assert annotations is not None and annotations.read_only_hint is True


async def test_rest_empty_state(app: FastAPI) -> None:
    body = (await get(app, "/inflation")).json()
    assert body["state"] == "no_data" and body["personal_pct"] is None and body["categories"] == []


async def test_inflation_line_in_rest_and_weekly_review(app: FastAPI, session: Session) -> None:
    empty = await get(app, "/inflation")
    assert empty.json()["line"] is None
    assert (await get(app, "/weekly-review")).json()["inflation_line"] is None

    seed(session)

    line = (await get(app, "/inflation")).json()["line"]
    assert line.startswith("Your prices rose ") and "the headline says 1.9%" in line
    assert "Food +6.1% is why." in line and "Behind your allowance: Transport." in line
    assert (await get(app, "/weekly-review")).json()["inflation_line"] == line
