from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.api.ui_events import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
AT = "2026-11-30T11:00:00Z"


def make_app(database_url: str, session: Session, **extra: object) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57, **extra)  # type: ignore[arg-type]
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    yield from make_app(database_url, session)


async def post(
    app: FastAPI, body: object, client: tuple[str, int] = ("127.0.0.1", 1)
) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=client)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.post("/ui-events", json=body)


def stored(session: Session) -> list[tuple[str, str, int]]:
    result = session.execute(text("SELECT card_id, kind, count FROM ui_event_daily ORDER BY 1, 2"))
    return [(r[0], r[1], r[2]) for r in result]


async def test_valid_batch_is_rolled_up(app: FastAPI, session: Session) -> None:
    events = [
        {"card": "weather", "kind": "view", "at": AT},
        {"card": "weather", "kind": "view", "at": AT},
        {"card": "tasks", "kind": "tap", "at": AT},
    ]
    r = await post(app, {"events": events})
    assert r.status_code == 202
    assert r.json() == {"accepted": 3}
    assert stored(session) == [("tasks", "tap", 1), ("weather", "view", 2)]
    await post(app, {"events": events[:1]})
    assert stored(session)[1] == ("weather", "view", 3)


@pytest.mark.parametrize("card", ["Weather", "has space", "x" * 41, "", "a/b", "http://x.dk"])
async def test_bad_card_id_is_rejected(app: FastAPI, session: Session, card: str) -> None:
    r = await post(app, {"events": [{"card": card, "kind": "view", "at": AT}]})
    assert r.status_code == 422
    assert stored(session) == []


async def test_bad_kind_is_rejected(app: FastAPI) -> None:
    r = await post(app, {"events": [{"card": "weather", "kind": "typed", "at": AT}]})
    assert r.status_code == 422


async def test_extra_fields_are_rejected(app: FastAPI, session: Session) -> None:
    event = {"card": "weather", "kind": "view", "at": AT, "text": "secret"}
    assert (await post(app, {"events": [event]})).status_code == 422
    assert stored(session) == []


async def test_batch_size_limits(app: FastAPI) -> None:
    event = {"card": "weather", "kind": "view", "at": AT}
    assert (await post(app, {"events": [event] * 50})).status_code == 202
    assert (await post(app, {"events": [event] * 51})).status_code == 422
    assert (await post(app, {"events": []})).status_code == 422


async def test_timestamp_far_from_now_is_rejected(app: FastAPI) -> None:
    r = await post(app, {"events": [{"card": "a", "kind": "view", "at": "2020-01-01T00:00:00Z"}]})
    assert r.status_code == 422


async def test_rate_limited_per_device(app: FastAPI) -> None:
    body = {"events": [{"card": "weather", "kind": "view", "at": AT}]}
    codes = [(await post(app, body)).status_code for _ in range(40)]
    assert codes[:30] == [202] * 30
    assert set(codes[30:]) == {429}
    blocked = await post(app, body)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1
    # another device (client address) is unaffected
    assert (await post(app, body, client=("127.0.0.2", 1))).status_code == 202


async def test_unauthenticated_is_rejected(database_url: str, session: Session) -> None:
    app = next(make_app(database_url, session, auth_enforce=True))
    body = {"events": [{"card": "weather", "kind": "view", "at": AT}]}
    r = await post(app, body, client=("203.0.113.9", 1))
    assert r.status_code == 401
    assert stored(session) == []
