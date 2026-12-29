import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.models import UiLayoutRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
TOKEN = "s3cret"  # noqa: S105
HEADERS = {"X-Admin-Token": TOKEN}
EMPTY = {"version": None, "doc": None, "can_undo": False}


def make_app(database_url: str, session: Session, admin_token: str | None) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        admin_token=None if admin_token is None else SecretStr(admin_token),
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = make_app(database_url, session, TOKEN)
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


def make_doc(label: str = "Home") -> dict[str, Any]:
    return {
        "pages": [{"id": "home", "label": label, "button": True, "custom": False}],
        "areas": {"home:main": [{"section": "weather", "always": False, "placed": True}]},
        "known": ["weather"],
    }


async def put(app: FastAPI, base: int | None, doc: dict[str, Any]) -> httpx.Response:
    body = {"base_version": base, "doc": doc}
    return await call(app, "PUT", "/admin/layout", json=body, headers=HEADERS)


async def undo(app: FastAPI, base: int) -> httpx.Response:
    body = {"base_version": base}
    return await call(app, "POST", "/admin/layout/undo", json=body, headers=HEADERS)


async def read(app: FastAPI) -> Any:
    r = await call(app, "GET", "/ui/layout")
    assert r.status_code == 200
    return r.json()


async def test_empty_hub_has_no_layout(app: FastAPI) -> None:
    assert await read(app) == EMPTY


async def test_save_then_read_returns_the_doc(app: FastAPI) -> None:
    r = await put(app, None, make_doc("  Home  "))
    assert r.status_code == 200
    saved = r.json()
    assert saved["doc"] == make_doc("Home") and saved["can_undo"] is True
    assert isinstance(saved["version"], int)
    assert await read(app) == saved


async def test_stale_base_is_409(app: FastAPI) -> None:
    first = (await put(app, None, make_doc("A"))).json()
    second = (await put(app, first["version"], make_doc("B"))).json()
    assert (await put(app, first["version"], make_doc("C"))).status_code == 409
    assert (await put(app, None, make_doc("C"))).status_code == 409
    assert (await undo(app, first["version"])).status_code == 409
    assert await read(app) == second


async def test_undo_restores_previous_then_default(app: FastAPI) -> None:
    a = (await put(app, None, make_doc("A"))).json()
    b = (await put(app, a["version"], make_doc("B"))).json()
    r = await undo(app, b["version"])
    assert r.status_code == 200
    assert r.json() == a
    r = await undo(app, a["version"])
    assert r.status_code == 200
    assert r.json() == EMPTY
    assert await read(app) == EMPTY


async def test_undo_with_nothing_saved_is_409(app: FastAPI) -> None:
    assert (await undo(app, 1)).status_code == 409


@pytest.mark.parametrize("headers", [{}, {"X-Admin-Token": "wrong"}])
async def test_wrong_token_is_401(app: FastAPI, headers: dict[str, str]) -> None:
    body = {"base_version": None, "doc": make_doc()}
    r = await call(app, "PUT", "/admin/layout", json=body, headers=headers)
    assert r.status_code == 401
    r = await call(app, "POST", "/admin/layout/undo", json={"base_version": 1}, headers=headers)
    assert r.status_code == 401
    assert await read(app) == EMPTY


async def test_no_admin_token_configured_is_404(database_url: str, session: Session) -> None:
    app = make_app(database_url, session, None)
    try:
        assert (await put(app, None, make_doc())).status_code == 404
        assert (await undo(app, 1)).status_code == 404
    finally:
        app.state.engine.dispose()


async def assert_rejected(app: FastAPI, doc: dict[str, Any]) -> None:
    r = await put(app, None, doc)
    assert r.status_code == 422, r.text
    assert await read(app) == EMPTY


async def test_same_section_twice_in_one_area_is_422(app: FastAPI) -> None:
    doc = make_doc()
    doc["areas"]["home:main"] *= 2
    await assert_rejected(app, doc)


async def test_duplicate_page_id_is_422(app: FastAPI) -> None:
    doc = make_doc()
    doc["pages"] *= 2
    await assert_rejected(app, doc)


async def test_bad_id_and_blank_label_are_422(app: FastAPI) -> None:
    for bad in ["", "Home", "-home", "a b", "a" * 61, "home\n"]:
        doc = make_doc()
        doc["pages"][0]["id"] = bad
        await assert_rejected(app, doc)
        doc = make_doc()
        doc["areas"] = {bad: []}
        await assert_rejected(app, doc)
        doc = make_doc()
        doc["areas"]["home:main"][0]["section"] = bad
        await assert_rejected(app, doc)
        doc = make_doc()
        doc["known"] = [bad]
        await assert_rejected(app, doc)
    for label in ["", "   ", "x" * 41]:
        await assert_rejected(app, make_doc(label))


@pytest.mark.parametrize("label", ["a\x00b", "a\x07b", "a\nb", "a\x9fb"])
async def test_label_with_a_character_the_store_cannot_keep_is_422(
    app: FastAPI, label: str
) -> None:
    r = await put(app, None, make_doc(label))
    assert r.status_code == 422, r.text
    assert await read(app) == EMPTY


async def test_second_writer_waits_for_the_first_and_then_gets_409(
    database_url: str, engine: Engine
) -> None:
    """Two real sessions: the other tests share one, so the table lock never blocks in them."""

    def own_session() -> Iterator[Repository]:
        with Session(engine) as session:
            session.execute(text("SET LOCAL lock_timeout = '10s'"))
            yield Repository(session)

    app = make_app(database_url, Session(engine), TOKEN)
    app.dependency_overrides[get_repo] = own_session
    waiting = text(
        "SELECT count(*) FROM pg_locks WHERE NOT granted AND relation = 'ui_layout'::regclass"
    )
    try:
        with Session(engine) as first, engine.connect() as watcher:
            repo = Repository(first)
            repo.lock_ui_layout()
            repo.add_ui_layout(None, make_doc("first"), NOW)
            second = asyncio.create_task(put(app, None, make_doc("second")))
            async with asyncio.timeout(5):
                while not watcher.scalar(waiting):
                    assert not second.done(), "the second writer did not wait"
                    await asyncio.sleep(0.01)
            first.commit()
            assert (await second).status_code == 409
        assert (await read(app))["doc"] == make_doc("first")
    finally:
        with engine.begin() as conn:
            conn.execute(delete(UiLayoutRow))
        app.state.engine.dispose()


async def test_limits_and_extra_fields_are_422(app: FastAPI) -> None:
    page = make_doc()["pages"][0]
    placement = make_doc()["areas"]["home:main"][0]
    too_big: list[dict[str, Any]] = [
        {"pages": [{**page, "id": f"p{i}"} for i in range(61)]},
        {"areas": {f"a{i}": [] for i in range(101)}},
        {"areas": {"a": [{**placement, "section": f"s{i}"} for i in range(301)]}},
        {"known": [f"s{i}" for i in range(1001)]},
        {"extra": 1},
        {"pages": [{**page, "extra": 1}]},
        {"areas": {"a": [{**placement, "extra": 1}]}},
    ]
    for change in too_big:
        await assert_rejected(app, {**make_doc(), **change})


async def test_only_last_50_versions_are_kept(app: FastAPI, session: Session) -> None:
    base: int | None = None
    for i in range(55):
        r = await put(app, base, make_doc(f"v{i}"))
        assert r.status_code == 200
        base = r.json()["version"]
    assert session.scalar(select(func.count()).select_from(UiLayoutRow)) == 50
    state = await read(app)
    for _ in range(49):
        r = await undo(app, state["version"])
        assert r.status_code == 200
        state = r.json()
    assert state["doc"] == make_doc("v5") and state["can_undo"] is False
    assert (await undo(app, state["version"])).status_code == 409
    assert await read(app) == state
