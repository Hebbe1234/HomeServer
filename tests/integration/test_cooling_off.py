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
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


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


async def test_added_item_shows_with_decide_on(app: FastAPI) -> None:
    created = await call(
        app, "POST", "/cooling-off", json={"name": "Kindle", "price": 1099, "link": "https://a.dk"}
    )
    assert created.status_code == 201
    assert created.json()["decide_on"] == "2026-12-18"
    listed = (await call(app, "GET", "/cooling-off")).json()
    assert [i["name"] for i in listed["open"]] == ["Kindle"]
    item = listed["open"][0]
    assert item["price"] == 1099 and item["due"] is False and item["link"] == "https://a.dk"
    assert listed["decided"] == []
    assert listed["cooling_off_days"] == 14


async def test_due_flag_and_decided_split(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    old = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    repo.add_cooling_item("Old", 10, None, old, 14)
    done = repo.add_cooling_item("Done", 20, None, old, 14)
    repo.set_cooling_outcome(done.id, "drop", NOW)
    listed = (await call(app, "GET", "/cooling-off")).json()
    assert [(i["name"], i["due"]) for i in listed["open"]] == [("Old", True)]
    assert [(i["name"], i["outcome"]) for i in listed["decided"]] == [("Done", "drop")]


@pytest.mark.parametrize(
    "body",
    [
        {"name": "", "price": 5},
        {"name": "x" * 121, "price": 5},
        {"name": "a", "price": -1},
        {"name": "a", "price": 1_000_001},
        {"name": "a", "price": 5, "link": "javascript:alert(1)"},
        {"name": "a"},
    ],
)
async def test_invalid_input_is_422(app: FastAPI, body: dict[str, object]) -> None:
    assert (await call(app, "POST", "/cooling-off", json=body)).status_code == 422
    assert (await call(app, "GET", "/cooling-off")).json()["open"] == []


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


async def test_mcp_add_wish_then_list_wishes(app: FastAPI) -> None:
    async with connect(app) as client:
        added = await client.call_tool("add_wish", {"name": "Kindle", "price": 1099})
        assert added.is_error is False
        assert added.structured_content is not None
        assert added.structured_content["decide_on"] == "2026-12-18"
        listed = await client.call_tool("list_wishes", {})
    assert listed.structured_content is not None
    assert [i["name"] for i in listed.structured_content["open"]] == ["Kindle"]


async def test_mcp_add_wish_rejects_bad_input(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("add_wish", {"name": "", "price": 5})
        assert result.is_error is True
        result = await client.call_tool(
            "add_wish", {"name": "a", "price": 5, "link": "file:///etc/passwd"}
        )
        assert result.is_error is True


def test_migration_creates_and_drops_cooling_item(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("cooling_item")}
    assert {
        "id", "name", "price_dkk", "link", "added_at", "decide_on", "outcome",
        "decided_at", "snoozed_count",
    } <= cols  # fmt: skip
    try:
        command.downgrade(config, "0033")
        assert "cooling_item" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "cooling_item" in inspect(engine).get_table_names()


async def test_due_item_card_has_budget_and_duplicates(app: FastAPI, session: Session) -> None:
    from homeserver.sources.base import Record
    from homeserver.store.repo import SearchDoc

    repo = Repository(session)
    at = NOW - timedelta(minutes=5)
    payload = {
        "id": "c1",
        "group": "Fun",
        "name": "Fun money",
        "budgeted": 1000.0,
        "activity": -200.0,
        "balance": 800.0,
        "month": "2026-12-01",
    }
    repo.upsert_record(Record("ynab", "category", "2026-12-01:c1", payload, at))
    repo.mark_success("ynab", at)
    repo.sync_search_source(
        "library", [SearchDoc(ref="b1", title="Kindle Paperwhite manual", url_hint="library")]
    )
    repo.add_cooling_item("Kindle", 1099, None, datetime(2026, 11, 1, 12, 0, tzinfo=UTC), 14)
    repo.add_cooling_item("Fresh", 10, None, NOW, 14)
    session.flush()
    listed = (await call(app, "GET", "/cooling-off")).json()
    by_name = {i["name"]: i for i in listed["open"]}
    card = by_name["Kindle"]["card"]
    assert card["budget"]["category"]["over_by"] == 299.0
    assert "Fun money: 800 kr left, over by 299 kr" in card["lines"]
    assert [(d["source"], d["title"]) for d in card["duplicates"]] == [
        ("library", "Kindle Paperwhite manual")
    ]
    assert "card" not in by_name["Fresh"]


async def test_card_degrades_without_ynab(app: FastAPI, session: Session) -> None:
    Repository(session).add_cooling_item("Old", 10, None, datetime(2026, 11, 1, tzinfo=UTC), 14)
    session.flush()
    card = (await call(app, "GET", "/cooling-off")).json()["open"][0]["card"]
    assert card["budget"]["available"] is False
    assert card["duplicates"] == []


async def test_mcp_list_wishes_includes_card_for_due_item(app: FastAPI, session: Session) -> None:
    Repository(session).add_cooling_item("Old", 10, None, datetime(2026, 11, 1, tzinfo=UTC), 14)
    session.flush()
    async with connect(app) as client:
        listed = await client.call_tool("list_wishes", {})
    assert listed.structured_content is not None
    assert "card" in listed.structured_content["open"][0]


OLD = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


async def test_answer_drop_buy_wait_flow(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    a = repo.add_cooling_item("A", 1000, None, OLD, 14)
    b = repo.add_cooling_item("B", 500, None, OLD, 14)
    c = repo.add_cooling_item("C", 70, None, OLD, 14)
    session.flush()
    assert (await call(app, "POST", f"/cooling-off/{a.id}/answer", json={"answer": "drop"})).json()[
        "outcome"
    ] == "drop"
    assert (await call(app, "POST", f"/cooling-off/{b.id}/answer", json={"answer": "buy"})).json()[
        "outcome"
    ] == "buy"
    waited = (
        await call(app, "POST", f"/cooling-off/{c.id}/answer", json={"answer": "wait"})
    ).json()
    assert waited["decide_on"] == "2026-12-18" and waited["snoozed_count"] == 1
    assert waited["outcome"] is None and waited["due"] is False

    listed = (await call(app, "GET", "/cooling-off")).json()
    assert [i["name"] for i in listed["open"]] == ["C"]
    assert {i["name"] for i in listed["decided"]} == {"A", "B"}
    assert listed["saved_total"] == 1000  # only the drop saves


async def test_answer_twice_is_409_unknown_404_bad_answer_422(
    app: FastAPI, session: Session
) -> None:
    item = Repository(session).add_cooling_item("A", 1, None, OLD, 14)
    session.flush()
    url = f"/cooling-off/{item.id}/answer"
    assert (await call(app, "POST", url, json={"answer": "buy"})).status_code == 200
    assert (await call(app, "POST", url, json={"answer": "drop"})).status_code == 409
    assert (
        await call(app, "POST", "/cooling-off/999999/answer", json={"answer": "buy"})
    ).status_code == 404
    assert (await call(app, "POST", url, json={"answer": "maybe"})).status_code == 422


async def test_mcp_answer_wish(app: FastAPI, session: Session) -> None:
    item = Repository(session).add_cooling_item("A", 250, None, OLD, 14)
    session.flush()
    async with connect(app) as client:
        done = await client.call_tool("answer_wish", {"wish_id": item.id, "answer": "drop"})
        assert done.is_error is False
        again = await client.call_tool("answer_wish", {"wish_id": item.id, "answer": "buy"})
        assert again.is_error is True
        missing = await client.call_tool("answer_wish", {"wish_id": 999999, "answer": "buy"})
        assert missing.is_error is True
    # not another MCP call: the shared test session races with the previous call's ledger write
    assert (await call(app, "GET", "/cooling-off")).json()["saved_total"] == 250
