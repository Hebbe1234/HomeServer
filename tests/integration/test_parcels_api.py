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

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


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


async def test_create_returns_a_registered_looking_parcel(app: FastAPI) -> None:
    r = await call(app, "POST", "/parcels", json={"number": " RR123456789CN ", "label": "Shoes"})
    assert r.status_code == 201
    body = r.json()
    assert body["tracking_number"] == "RR123456789CN"
    assert body["label"] == "Shoes"
    assert body["status"] == "unknown" and body["archived"] is False
    assert body["delivered_at"] is None and body["carrier"] is None


async def test_duplicate_number_is_409(app: FastAPI) -> None:
    await call(app, "POST", "/parcels", json={"number": "AB12345", "label": "a"})
    r = await call(app, "POST", "/parcels", json={"number": "AB12345", "label": "b"})
    assert r.status_code == 409


@pytest.mark.parametrize("number", ["", "   ", "X" * 51])
async def test_empty_or_long_number_is_422(app: FastAPI, number: str) -> None:
    r = await call(app, "POST", "/parcels", json={"number": number, "label": "x"})
    assert r.status_code == 422


async def test_list_puts_active_first(app: FastAPI, session: Session) -> None:
    a = (await call(app, "POST", "/parcels", json={"number": "AAAAA1"})).json()
    b = (await call(app, "POST", "/parcels", json={"number": "BBBBB2"})).json()
    c = (await call(app, "POST", "/parcels", json={"number": "CCCCC3"})).json()
    await call(app, "PATCH", f"/parcels/{b['id']}", json={"archived": True})
    ids = [p["id"] for p in (await call(app, "GET", "/parcels")).json()]
    assert ids == [c["id"], a["id"], b["id"]]


async def test_patch_label_and_archive(app: FastAPI) -> None:
    p = (await call(app, "POST", "/parcels", json={"number": "AAAAA1", "label": "old"})).json()
    r = await call(app, "PATCH", f"/parcels/{p['id']}", json={"label": "new", "carrier": "3011"})
    assert r.status_code == 200
    assert r.json()["label"] == "new" and r.json()["carrier"] == "3011"
    assert (await call(app, "PATCH", "/parcels/9999", json={"label": "x"})).status_code == 404
    long_label = "x" * 201
    r = await call(app, "PATCH", f"/parcels/{p['id']}", json={"label": long_label})
    assert r.status_code == 422


async def test_delete(app: FastAPI) -> None:
    p = (await call(app, "POST", "/parcels", json={"number": "AAAAA1"})).json()
    assert (await call(app, "DELETE", f"/parcels/{p['id']}")).status_code == 204
    assert (await call(app, "DELETE", f"/parcels/{p['id']}")).status_code == 404
    assert (await call(app, "GET", "/parcels")).json() == []
