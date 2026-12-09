from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)  # 11:00 in Copenhagen


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, path: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, path, **kw)  # type: ignore[arg-type]


def store_event(session: Session, title: str, start: datetime, end: datetime) -> None:
    ev = {
        "id": "e1",
        "summary": title,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "all_day": False,
    }
    Repository(session).upsert_record(
        Record("gcal", "event_snapshot", "latest", {"events": [ev]}, T0)
    )
    session.flush()


async def test_default_is_off(app: FastAPI) -> None:
    body = (await call(app, "GET", "/guest-mode")).json()
    assert body == {"active": False, "reason": None, "until": None}


async def test_post_on_then_get_and_today(app: FastAPI) -> None:
    r = await call(app, "POST", "/guest-mode", json={"on": True})
    assert r.status_code == 200
    assert r.json()["active"] is True and r.json()["reason"] == "manual"
    assert datetime.fromisoformat(r.json()["until"]) == datetime(2026, 12, 13, 3, 0, tzinfo=UTC)
    assert (await call(app, "GET", "/guest-mode")).json()["active"] is True
    today = (await call(app, "GET", "/today")).json()
    assert today["guest"]["active"] is True and today["guest"]["reason"] == "manual"


async def test_post_off(app: FastAPI) -> None:
    await call(app, "POST", "/guest-mode", json={"on": True})
    r = await call(app, "POST", "/guest-mode", json={"on": False})
    assert r.json() == {"active": False, "reason": None, "until": None}
    assert (await call(app, "GET", "/today")).json()["guest"]["active"] is False


async def test_manual_expires_by_itself(app: FastAPI, clock: FixedClock) -> None:
    await call(app, "POST", "/guest-mode", json={"on": True})
    clock.advance(timedelta(hours=18))  # 05:00 next morning local
    assert (await call(app, "GET", "/guest-mode")).json()["active"] is False


async def test_calendar_keyword_triggers(app: FastAPI, session: Session) -> None:
    store_event(session, "Fødselsdag Emma", T0 + timedelta(minutes=30), T0 + timedelta(hours=4))
    body = (await call(app, "GET", "/guest-mode")).json()
    assert body["active"] is True and body["reason"] == "calendar"
    assert (await call(app, "GET", "/today")).json()["guest"]["reason"] == "calendar"


async def test_empty_keywords_disable_calendar(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, guest_keywords=""
    )
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    store_event(session, "Fødselsdag Emma", T0, T0 + timedelta(hours=4))
    assert (await call(app, "GET", "/guest-mode")).json()["active"] is False
    app.state.engine.dispose()


async def test_post_rejects_bad_body(app: FastAPI) -> None:
    assert (await call(app, "POST", "/guest-mode", json={})).status_code == 422


def guest_days(session: Session) -> list[tuple[str, str]]:
    rows = Repository(session).list_records("guest_mode", "guest_day")
    return sorted((r.payload["day"], r.payload["reason"]) for r in rows)


async def test_activation_is_recorded_once_per_day_and_reason(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    assert guest_days(session) == []
    await call(app, "GET", "/guest-mode")
    assert guest_days(session) == []  # inactive records nothing
    await call(app, "POST", "/guest-mode", json={"on": True})
    await call(app, "GET", "/guest-mode")
    await call(app, "GET", "/today")
    assert guest_days(session) == [("2026-12-12", "manual")]
    store_event(session, "Fødselsdag Emma", T0, T0 + timedelta(hours=4))
    await call(app, "POST", "/guest-mode", json={"on": False})
    assert guest_days(session) == [("2026-12-12", "manual")]  # off: calendar held back
    clock.advance(timedelta(days=1))
    await call(app, "POST", "/guest-mode", json={"on": True})
    assert guest_days(session) == [("2026-12-12", "manual"), ("2026-12-13", "manual")]
