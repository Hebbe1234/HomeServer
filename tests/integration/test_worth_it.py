from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime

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
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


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


def add_tx(session: Session, tid: str, day: str, amount: float, category: str) -> None:
    Repository(session).upsert_record(
        Record(
            "ynab",
            "transaction",
            tid,
            {"id": tid, "date": day, "amount": amount, "category_name": category},
            NOW,
        )
    )


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


async def test_next_card_for_old_electronics_purchase(app: FastAPI, session: Session) -> None:
    add_tx(session, "t-old", "2026-11-18", -899.0, "Electronics")  # 22 days
    add_tx(session, "t-new", "2026-11-30", -899.0, "Electronics")  # 10 days
    add_tx(session, "t-low", "2026-11-01", -120.0, "Electronics")
    add_tx(session, "t-food", "2026-11-01", -900.0, "Groceries")
    body = (await call(app, "GET", "/worth-it/next")).json()
    assert body["card"] == {
        "transaction_id": "t-old",
        "date": "2026-11-18",
        "amount": 899.0,
        "category": "Electronics",
        "days_ago": 22,
    }
    assert body["counts"] == {"yes": 0, "meh": 0, "no": 0}


async def test_answer_then_overwrite_and_second_card_withheld(
    app: FastAPI, session: Session
) -> None:
    add_tx(session, "a", "2026-11-01", -500.0, "Shopping")
    add_tx(session, "b", "2026-11-02", -600.0, "Shopping")
    first = await call(app, "POST", "/worth-it/a", json={"verdict": "yes"})
    assert first.status_code == 200 and first.json()["verdict"] == "yes"
    body = (await call(app, "GET", "/worth-it/next")).json()
    assert body["card"] is None  # one card per ISO week
    assert body["counts"] == {"yes": 1, "meh": 0, "no": 0}
    again = await call(app, "POST", "/worth-it/a", json={"verdict": "no"})
    assert again.json()["verdict"] == "no"
    body = (await call(app, "GET", "/worth-it/next")).json()
    assert body["counts"] == {"yes": 0, "meh": 0, "no": 1}


async def test_answer_validation(app: FastAPI, session: Session) -> None:
    add_tx(session, "a", "2026-11-01", -500.0, "Shopping")
    bad = await call(app, "POST", "/worth-it/a", json={"verdict": "maybe"})
    assert bad.status_code == 422
    unknown = await call(app, "POST", "/worth-it/nope", json={"verdict": "yes"})
    assert unknown.status_code == 404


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


async def test_mcp_get_worth_it(app: FastAPI, session: Session) -> None:
    add_tx(session, "a", "2026-11-01", -500.0, "Hobbies")
    async with connect(app) as client:
        result = await client.call_tool("get_worth_it", {})
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["card"]["transaction_id"] == "a"
    assert result.structured_content["counts"] == {"yes": 0, "meh": 0, "no": 0}


def test_migration_creates_and_drops_purchase_verdict(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("purchase_verdict")}
    assert {"transaction_id", "verdict", "answered_at"} <= cols
    try:
        command.downgrade(config, "0045")
        assert "purchase_verdict" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "purchase_verdict" in inspect(engine).get_table_names()
