from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.tap import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from homeserver.tap import TapRepo, TapTag
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57), clock=FixedClock(NOW)
    )
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def make_tag(session: Session, kind: str = "log", key: str | None = None) -> tuple[TapTag, str]:
    return TapRepo(session).create_tag("Took meds", kind, key)


async def test_valid_tap_creates_one_event_and_shows_page(app: FastAPI, session: Session) -> None:
    tag, token = make_tag(session)
    r = await call(app, f"/tap/{tag.id}?t={token}")
    assert r.status_code == 200
    assert "Logged: Took meds" in r.text and "Undo" in r.text
    assert r.headers["cache-control"] == "no-store"
    assert len(TapRepo(session).events()) == 1


async def test_page_snapshot(app: FastAPI, session: Session) -> None:
    tag, token = make_tag(session)
    r = await call(app, f"/tap/{tag.id}?t={token}")
    ev = TapRepo(session).events()[0][1]
    assert r.text == (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Tap</title></head>"
        '<body style="font-family:system-ui,sans-serif;font-size:1.4rem;padding:2rem;'
        'text-align:center"><p>Logged: Took meds</p>'
        f'<p><a href="/tap/{tag.id}/undo?t={token}&amp;e={ev.id}">Undo</a></p></body></html>'
    )


async def test_second_tap_within_60s_adds_nothing(app: FastAPI, session: Session) -> None:
    tag, token = make_tag(session)
    await call(app, f"/tap/{tag.id}?t={token}")
    r = await call(app, f"/tap/{tag.id}?t={token}")
    assert r.status_code == 200
    assert len(TapRepo(session).events()) == 1


@pytest.mark.parametrize("suffix", ["?t=wrong", "", "?t="])
async def test_bad_token_is_neutral_404_and_records_nothing(
    app: FastAPI, session: Session, suffix: str
) -> None:
    tag, _ = make_tag(session)
    r = await call(app, f"/tap/{tag.id}{suffix}")
    assert r.status_code == 404 and r.json() == {"detail": "Not found"}
    assert TapRepo(session).events() == []


async def test_unknown_tag_matches_bad_token_response(app: FastAPI, session: Session) -> None:
    tag, _ = make_tag(session)
    a = await call(app, "/tap/999999?t=x")
    b = await call(app, f"/tap/{tag.id}?t=x")
    assert (a.status_code, a.text) == (b.status_code, b.text)


async def test_undo_hides_event(app: FastAPI, session: Session) -> None:
    tag, token = make_tag(session)
    await call(app, f"/tap/{tag.id}?t={token}")
    ev = TapRepo(session).events()[0][1]
    r = await call(app, f"/tap/{tag.id}/undo?t={token}&e={ev.id}")
    assert r.status_code == 200 and "Undone" in r.text
    assert TapRepo(session).events() == []
    bad = await call(app, f"/tap/{tag.id}/undo?t=nope&e={ev.id}")
    assert bad.status_code == 404


async def test_ack_tag_feeds_acked(app: FastAPI, session: Session) -> None:
    tag, token = make_tag(session, "ack", "plants")
    r = await call(app, f"/tap/{tag.id}?t={token}")
    assert "Done: Took meds" in r.text
    assert TapRepo(session).acked("plants", NOW)


async def test_label_is_escaped(app: FastAPI, session: Session) -> None:
    tag, token = TapRepo(session).create_tag("<b>x</b>", "log", None)
    r = await call(app, f"/tap/{tag.id}?t={token}")
    assert "<b>x</b>" not in r.text and "&lt;b&gt;" in r.text


async def test_public_even_when_auth_is_enforced(database_url: str, session: Session) -> None:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57, auth_enforce=True),
        clock=FixedClock(NOW),
    )
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    try:
        tag, token = make_tag(session)
        assert (await call(app, f"/tap/{tag.id}?t={token}")).status_code == 200
        assert (await call(app, "/welfare/status")).status_code in (401, 403)
    finally:
        app.state.engine.dispose()


async def test_timer_tap_shows_end_time(app: FastAPI, session: Session) -> None:
    tag, token = TapRepo(session).create_tag("Laundry", "timer", None, timer_minutes=55)
    r = await call(app, f"/tap/{tag.id}?t={token}")
    assert r.status_code == 200
    assert "Timer: Laundry" in r.text and "ends 13:55" in r.text


async def test_disabled_tag_is_404(app: FastAPI, session: Session) -> None:
    tag, token = make_tag(session)
    TapRepo(session).set_enabled(tag.id, False)
    assert (await call(app, f"/tap/{tag.id}?t={token}")).status_code == 404
