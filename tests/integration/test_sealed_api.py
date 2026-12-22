import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.pencil import SEALED_LABEL
from homeserver.store.models import SealedEveningRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_mcp import connect

START = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)  # 19:00 local; reveal at 16:00 UTC
REVEAL = START - timedelta(hours=2)
SECRETS = ("Secret Film", "Alt One", "Alt Two", "Biffen", "Hemmeligt", "example.org")


def _snap(title: str, start: datetime) -> dict[str, Any]:
    return {
        "title": title,
        "kind": "film",
        "venue": "Biffen",
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=2)).isoformat(),
        "url": "https://example.org/Hemmeligt",
        "price": 95.0,
        "reasons": ["Hemmeligt"],
        "event_ref": title,
    }


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(START - timedelta(hours=3))  # an hour before the reveal


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


@pytest.fixture
def row(session: Session) -> int:
    session.query(SealedEveningRow).delete()
    r = SealedEveningRow(
        month="2026-12",
        event=_snap("Secret Film", START),
        evening=START.date(),
        reveal_at=REVEAL,
        status="sealed",
        alternatives=[
            _snap("Alt One", START + timedelta(days=1)),
            _snap("Alt Two", START + timedelta(days=2)),
        ],
        created_at=REVEAL - timedelta(days=7),
    )
    session.add(r)
    session.commit()
    return int(r.id)


async def call(app: FastAPI, method: str, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url)


async def test_three_hours_before_the_event_nothing_leaks(app: FastAPI, row: int) -> None:
    res = await call(app, "GET", "/sealed")
    body = res.json()["sealed"]
    assert body["label"] == SEALED_LABEL
    assert set(body) == {"id", "label", "date", "reveal_at", "status", "alternatives_left"}
    assert body["status"] == "sealed"
    assert body["id"] == row
    text = json.dumps(res.json())
    assert not any(s in text for s in SECRETS)


async def test_one_hour_before_the_event_shows_the_full_event(
    app: FastAPI, row: int, clock: FixedClock
) -> None:
    clock.advance(timedelta(hours=2))
    body = (await call(app, "GET", "/sealed")).json()["sealed"]
    assert body["event"]["title"] == "Secret Film"
    assert [a["title"] for a in body["alternatives"]] == ["Alt One", "Alt Two"]
    assert "travel_seconds" in body


async def test_no_row_is_null(app: FastAPI, session: Session) -> None:
    session.query(SealedEveningRow).delete()
    session.commit()
    assert (await call(app, "GET", "/sealed")).json() == {"sealed": None}


async def test_early_reveal_works_once(app: FastAPI, row: int) -> None:
    res = await call(app, "POST", f"/sealed/{row}/reveal")
    assert res.status_code == 200
    assert res.json()["sealed"]["status"] == "revealed"
    assert res.json()["sealed"]["event"]["title"] == "Secret Film"
    assert (await call(app, "POST", f"/sealed/{row}/reveal")).status_code == 409
    assert (await call(app, "POST", "/sealed/99999/reveal")).status_code == 404


async def test_swap_uses_each_alternative_then_409(
    app: FastAPI, row: int, session: Session
) -> None:
    first = await call(app, "POST", f"/sealed/{row}/swap")
    assert first.status_code == 200
    body = first.json()["sealed"]
    assert body["status"] == "swapped"
    assert "event" not in body  # still sealed
    assert not any(s in json.dumps(first.json()) for s in SECRETS)
    session.expire_all()
    r = session.get(SealedEveningRow, row)
    assert r is not None and r.event["title"] == "Alt One"
    assert r.reveal_at == START + timedelta(days=1) - timedelta(hours=2)
    assert (await call(app, "POST", f"/sealed/{row}/swap")).status_code == 200
    session.expire_all()
    r = session.get(SealedEveningRow, row)
    assert r is not None and r.event["title"] == "Alt Two"
    assert (await call(app, "POST", f"/sealed/{row}/swap")).status_code == 409


async def test_swap_after_reveal_stays_revealed(app: FastAPI, row: int) -> None:
    await call(app, "POST", f"/sealed/{row}/reveal")
    body = (await call(app, "POST", f"/sealed/{row}/swap")).json()["sealed"]
    assert body["status"] == "revealed"
    assert body["event"]["title"] == "Alt One"


async def test_veto_is_idempotent_and_drops_it(app: FastAPI, row: int) -> None:
    assert (await call(app, "POST", f"/sealed/{row}/veto")).status_code == 200
    assert (await call(app, "POST", f"/sealed/{row}/veto")).status_code == 200
    assert (await call(app, "GET", "/sealed")).json() == {"sealed": None}
    assert (await call(app, "POST", f"/sealed/{row}/reveal")).status_code == 409
    assert (await call(app, "POST", f"/sealed/{row}/swap")).status_code == 409
    assert (await call(app, "GET", "/pencilled")).json() == []


async def test_guest_mode_shows_the_label_only_until_the_reveal_time(
    app: FastAPI, row: int, clock: FixedClock
) -> None:
    await call(app, "POST", f"/sealed/{row}/reveal")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        await client.post("/guest-mode", json={"on": True})
        early = await client.get("/sealed")
        clock.advance(timedelta(hours=1, minutes=30))
        later = await client.get("/sealed")
    body = early.json()["sealed"]
    assert set(body) == {"id", "label", "date", "reveal_at", "status", "alternatives_left"}
    assert not any(s in early.text for s in SECRETS)
    assert later.json()["sealed"]["event"]["title"] == "Secret Film"


async def test_mcp_tool_is_masked_then_full(app: FastAPI, row: int, clock: FixedClock) -> None:
    async with connect(app) as client:
        masked = await client.call_tool("get_sealed", {})
        clock.advance(timedelta(hours=2))
        full = await client.call_tool("get_sealed", {})
    assert masked.structured_content is not None
    assert not any(s in json.dumps(masked.structured_content) for s in SECRETS)
    assert masked.structured_content["sealed"]["label"] == SEALED_LABEL
    assert full.structured_content is not None
    assert full.structured_content["sealed"]["event"]["title"] == "Secret Film"


def _json(resp: httpx.Response) -> Any:
    return resp.json()


async def _post(app: FastAPI, url: str, body: dict[str, Any]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(url, json=body)


async def test_rating_after_the_evening_stores_it_and_a_second_rating_is_409(
    app: FastAPI, row: int, clock: FixedClock, session: Session
) -> None:
    await call(app, "POST", f"/sealed/{row}/reveal")
    clock.advance(timedelta(hours=7))  # evening is over
    ok = await _post(app, f"/sealed/{row}/rate", {"rating": 3})
    assert ok.status_code == 200
    assert ok.json()["sealed"]["status"] == "rated"
    assert ok.json()["sealed"]["rating"] == 3
    session.expire_all()
    stored = session.get(SealedEveningRow, row)
    assert stored is not None and stored.rating == 3 and stored.status == "rated"
    again = await _post(app, f"/sealed/{row}/rate", {"rating": 1})
    assert again.status_code == 409


async def test_rating_needs_a_revealed_evening_that_has_started(
    app: FastAPI, row: int, clock: FixedClock
) -> None:
    assert (await _post(app, f"/sealed/{row}/rate", {"rating": 2})).status_code == 409  # sealed
    await call(app, "POST", f"/sealed/{row}/reveal")
    assert (await _post(app, f"/sealed/{row}/rate", {"rating": 2})).status_code == 409  # not yet
    clock.advance(timedelta(hours=7))
    assert (await _post(app, f"/sealed/{row}/rate", {"rating": 4})).status_code == 422
    assert (await _post(app, "/sealed/9999/rate", {"rating": 2})).status_code == 404


async def test_a_vetoed_evening_cannot_be_rated(app: FastAPI, row: int, clock: FixedClock) -> None:
    await call(app, "POST", f"/sealed/{row}/veto")
    clock.advance(timedelta(hours=7))
    assert (await _post(app, f"/sealed/{row}/rate", {"rating": 3})).status_code == 409


async def test_swapping_marks_the_evening_so_it_has_no_taste_effect(
    app: FastAPI, row: int, session: Session
) -> None:
    await call(app, "POST", f"/sealed/{row}/swap")
    session.expire_all()
    stored = session.get(SealedEveningRow, row)
    assert stored is not None and stored.event["swapped"] is True
