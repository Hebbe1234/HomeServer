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

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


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


async def test_add_list_upcoming_gift_and_delete_flow(app: FastAPI) -> None:
    created = await call(
        app,
        "POST",
        "/birthdays/people",
        json={"name": "Mette", "month": 12, "day": 1, "year": 1990, "notes": "sister"},
    )
    assert created.status_code == 201
    person = created.json()
    assert person["name"] == "Mette"
    assert person["gift_ideas"] == []

    gift = await call(
        app, "POST", f"/birthdays/people/{person['id']}/gifts", json={"text": "blue scarf"}
    )
    assert gift.status_code == 201
    gift_id = gift.json()["id"]

    people = (await call(app, "GET", "/birthdays/people")).json()
    assert [p["name"] for p in people] == ["Mette"]
    assert [g["text"] for g in people[0]["gift_ideas"]] == ["blue scarf"]

    upcoming = (await call(app, "GET", "/birthdays?within=14")).json()
    assert upcoming == [
        {
            "name": "Mette",
            "date": "2026-12-01",
            "days_until": 7,
            "turning": 36,
            "notes": "sister",
            "gift_ideas": ["blue scarf"],
        }
    ]
    assert (await call(app, "GET", "/birthdays?within=3")).json() == []

    assert (await call(app, "DELETE", f"/birthdays/gifts/{gift_id}")).status_code == 204
    assert (await call(app, "GET", "/birthdays/people")).json()[0]["gift_ideas"] == []
    assert (await call(app, "DELETE", f"/birthdays/people/{person['id']}")).status_code == 204
    assert (await call(app, "GET", "/birthdays/people")).json() == []


async def test_upcoming_is_empty_list_without_data(app: FastAPI) -> None:
    response = await call(app, "GET", "/birthdays")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "body",
    [
        {"name": "X", "month": 2, "day": 30},
        {"name": "X", "month": 13, "day": 1},
        {"name": "  ", "month": 1, "day": 1},
        {"name": "X", "month": 2, "day": 29, "year": 2023},
        {"month": 1, "day": 1},
    ],
)
async def test_bad_person_is_422(app: FastAPI, body: dict[str, object]) -> None:
    assert (await call(app, "POST", "/birthdays/people", json=body)).status_code == 422


async def test_empty_gift_text_is_422_and_bad_within_is_422(app: FastAPI) -> None:
    person = (
        await call(app, "POST", "/birthdays/people", json={"name": "A", "month": 1, "day": 1})
    ).json()
    bad = await call(app, "POST", f"/birthdays/people/{person['id']}/gifts", json={"text": " "})
    assert bad.status_code == 422
    assert (await call(app, "GET", "/birthdays?within=-1")).status_code == 422


async def test_unknown_ids_are_404(app: FastAPI) -> None:
    assert (await call(app, "DELETE", "/birthdays/people/999")).status_code == 404
    assert (await call(app, "DELETE", "/birthdays/gifts/999")).status_code == 404
    gift = await call(app, "POST", "/birthdays/people/999/gifts", json={"text": "x"})
    assert gift.status_code == 404
