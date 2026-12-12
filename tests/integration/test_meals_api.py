from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
BODY = {
    "name": "Pancakes",
    "servings": 4,
    "ingredients": [{"name": "milk", "qty": 2, "unit": "l"}],
    "notes": "",
}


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


async def test_recipe_crud(app: FastAPI) -> None:
    created = await call(app, "POST", "/meals/recipes", json=BODY)
    assert created.status_code == 201
    rid = created.json()["id"]
    assert created.json()["ingredients"] == BODY["ingredients"]
    assert [r["id"] for r in (await call(app, "GET", "/meals/recipes")).json()] == [rid]

    upd = await call(app, "PUT", f"/meals/recipes/{rid}", json={**BODY, "name": "Crepes"})
    assert upd.status_code == 200 and upd.json()["name"] == "Crepes"
    assert (await call(app, "PUT", "/meals/recipes/999999", json=BODY)).status_code == 404

    assert (await call(app, "DELETE", f"/meals/recipes/{rid}")).status_code == 204
    assert (await call(app, "DELETE", f"/meals/recipes/{rid}")).status_code == 404


async def test_recipe_validation(app: FastAPI) -> None:
    assert (
        await call(app, "POST", "/meals/recipes", json={**BODY, "name": " "})
    ).status_code == 422
    bad = {**BODY, "ingredients": [{"name": "milk", "qty": -1, "unit": "l"}]}
    assert (await call(app, "POST", "/meals/recipes", json=bad)).status_code == 422
    assert (
        await call(app, "POST", "/meals/recipes", json={**BODY, "servings": 0})
    ).status_code == 422


async def test_plan_set_range_clear(app: FastAPI) -> None:
    rid = (await call(app, "POST", "/meals/recipes", json=BODY)).json()["id"]
    put = await call(app, "PUT", "/meals/plan/2026-12-14", json={"recipe_id": rid})
    assert put.status_code == 200 and put.json()["recipe_id"] == rid
    await call(app, "PUT", "/meals/plan/2026-12-15", json={"free_text": "takeaway"})

    plan = (await call(app, "GET", "/meals/plan?from=2026-12-14&to=2026-12-20")).json()
    assert [(e["date"], e["recipe_id"], e["free_text"]) for e in plan] == [
        ("2026-12-14", rid, None),
        ("2026-12-15", None, "takeaway"),
    ]
    assert (await call(app, "DELETE", "/meals/plan/2026-12-14")).status_code == 204
    assert (await call(app, "DELETE", "/meals/plan/2026-12-14")).status_code == 404


async def test_plan_validation(app: FastAPI) -> None:
    assert (await call(app, "PUT", "/meals/plan/2026-12-14", json={})).status_code == 422
    unknown = await call(app, "PUT", "/meals/plan/2026-12-14", json={"recipe_id": 999999})
    assert unknown.status_code == 404
    assert (await call(app, "GET", "/meals/plan?from=2026-12-20&to=2026-12-14")).status_code == 422


async def test_today_has_tonight_and_tomorrow(app: FastAPI) -> None:
    empty = (await call(app, "GET", "/meals/today")).json()
    assert empty == {"today": None, "tomorrow": None}

    rid = (await call(app, "POST", "/meals/recipes", json=BODY)).json()["id"]
    await call(app, "PUT", "/meals/plan/2026-12-12", json={"recipe_id": rid})  # NOW is 12 Dec
    await call(app, "PUT", "/meals/plan/2026-12-13", json={"free_text": "takeaway"})
    got = (await call(app, "GET", "/meals/today")).json()
    assert got["today"] == {"date": "2026-12-12", "name": "Pancakes", "recipe_id": rid}
    assert got["tomorrow"] == {"date": "2026-12-13", "name": "takeaway", "recipe_id": None}
