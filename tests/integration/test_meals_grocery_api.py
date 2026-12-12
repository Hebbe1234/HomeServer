from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.meals.repo import Ingredient, MealsRepo
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
TASKS = "https://api.todoist.com/api/v1/tasks"


def make_app(database_url: str, session: Session, **extra: object) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        **extra,  # type: ignore[arg-type]
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    yield from make_app(
        database_url, session, todoist_token=SecretStr("tok"), grocery_project_id="proj9"
    )


@pytest.fixture
def app_no_token(database_url: str, session: Session) -> Iterator[FastAPI]:
    yield from make_app(database_url, session)


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


def seed(session: Session) -> MealsRepo:
    meals = MealsRepo(session)
    r = meals.add_recipe("Pancakes", 4, [Ingredient("milk", 2, "l"), Ingredient("egg", 3, "")], "")
    meals.set_plan(date(2026, 12, 14), r.id, None)  # Monday, ISO week 51
    return meals


async def test_push_creates_items_in_project_and_is_idempotent(
    app: FastAPI, session: Session
) -> None:
    meals = seed(session)
    with respx.mock() as mock:
        route = mock.post(TASKS).mock(return_value=httpx.Response(200, json={"id": "t"}))
        first = await call(app, "POST", "/meals/grocery/push?week=2026-W51")
        assert first.status_code == 200
        assert first.json()["created"] == 2 and first.json()["skipped"] == 0
        sent = [c.request.read() for c in route.calls]
        assert any(b'"content":"milk 2 l"' in s and b'"project_id":"proj9"' in s for s in sent)

        again = await call(app, "POST", "/meals/grocery/push?week=2026-W51")
        assert again.json()["created"] == 0 and again.json()["skipped"] == 2
        assert route.call_count == 2

        # a changed plan adds only the new item
        r2 = meals.add_recipe("Toast", 2, [Ingredient("bread", 1, "")], "")
        meals.set_plan(date(2026, 12, 15), r2.id, None)
        third = await call(app, "POST", "/meals/grocery/push?week=2026-W51")
        assert third.json()["created"] == 1 and third.json()["skipped"] == 2
        assert route.call_count == 3


async def test_default_week_is_the_current_one(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock() as mock:
        mock.post(TASKS).mock(return_value=httpx.Response(200, json={"id": "t"}))
        resp = await call(app, "POST", "/meals/grocery/push")
    assert resp.json()["week"] == "2026-W51" and resp.json()["created"] == 2


async def test_todoist_failure_is_502_without_token(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock() as mock:
        mock.post(TASKS).mock(return_value=httpx.Response(500))
        resp = await call(app, "POST", "/meals/grocery/push?week=2026-W51")
    assert resp.status_code == 502 and "tok" not in resp.text


async def test_not_configured_and_bad_week(
    app: FastAPI, app_no_token: FastAPI, session: Session
) -> None:
    seed(session)
    assert (await call(app_no_token, "POST", "/meals/grocery/push")).status_code == 503
    assert (await call(app, "POST", "/meals/grocery/push?week=bogus")).status_code == 422


async def test_get_list_preview(app: FastAPI, session: Session) -> None:
    seed(session)
    resp = await call(app, "GET", "/meals/grocery?week=2026-W51")
    assert [i["text"] for i in resp.json()["items"]] == ["egg 3", "milk 2 l"]
