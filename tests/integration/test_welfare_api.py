from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.welfare import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from homeserver.welfare_job import check
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)  # 13:00 in Copenhagen


def make_app(database_url: str, session: Session, **kw: object) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57, **kw)  # type: ignore[arg-type]
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = make_app(database_url, session, welfare_enabled=True)
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


async def test_status_ok_without_data(app: FastAPI) -> None:
    body = (await call(app, "GET", "/welfare/status")).json()
    assert body["enabled"] is True and body["state"] == "ok"
    assert body["hours_since_last_sign"] is None and body["snooze_until"] is None


async def test_status_reports_freshest_signal(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("checkin", "checkin", "d", {}, NOW - timedelta(hours=5)))
    body = (await call(app, "GET", "/welfare/status")).json()
    assert body["last_signal"] == "checkin" and body["hours_since_last_sign"] == 5.0


async def test_ok_resets_a_nudge(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("checkin", "checkin", "d", {}, NOW - timedelta(hours=40)))
    settings: Settings = app.state.settings
    check(repo, settings, FixedClock(NOW))
    assert (await call(app, "GET", "/welfare/status")).json()["state"] == "nudge"

    r = await call(app, "POST", "/welfare/ok")
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "ok" and body["last_signal"] == "im_fine"
    assert body["hours_since_last_sign"] == 0.0
    assert (await call(app, "GET", "/welfare/status")).json()["state"] == "ok"


async def test_away_snoozes_until_the_date(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("checkin", "checkin", "d", {}, NOW - timedelta(hours=80)))
    r = await call(app, "POST", "/welfare/away", json={"until": "2026-12-10"})
    assert r.status_code == 200
    assert r.json()["snooze_until"].startswith("2026-12-09T23:00:00")  # local midnight, UTC+1
    settings: Settings = app.state.settings
    assert check(repo, settings, FixedClock(NOW)) == ()  # snoozed: no nudge


@pytest.mark.parametrize("until", ["2026-12-01", "2026-11-01", "2027-06-01", "nonsense"])
async def test_away_validates_the_date(app: FastAPI, until: str) -> None:
    assert (await call(app, "POST", "/welfare/away", json={"until": until})).status_code == 422


async def test_disabled_reports_ok_and_off(database_url: str, session: Session) -> None:
    app = make_app(database_url, session)
    try:
        body = (await call(app, "GET", "/welfare/status")).json()
        assert body["enabled"] is False and body["state"] == "ok"
    finally:
        app.state.engine.dispose()
