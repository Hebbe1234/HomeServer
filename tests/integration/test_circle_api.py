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

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _meet(session: Session, who: str, last_days_ago: int, gap: int = 14, n: int = 4) -> None:
    repo = Repository(session)
    for i in range(n):
        at = NOW - timedelta(days=last_days_ago + gap * i)
        key = f"{who}{i}"
        event = {"id": key, "summary": f"Frokost med {who}", "start": at.isoformat()}
        repo.upsert_record(Record("gcal", "event_history", key, event, at))
    session.flush()


async def _call(app: FastAPI, method: str, path: str, **kw: object) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.request(method, path, **kw)  # type: ignore[arg-type]


def _birthday(session: Session, name: str) -> int:
    return Repository(session).add_person(name, 5, 17, None, None, NOW).id


async def test_birthday_person_appears_without_setup(app: FastAPI, session: Session) -> None:
    _birthday(session, "Mette Hansen")
    _meet(session, "Mette", last_days_ago=60)  # gap 14, 60 days ago -> ratio ~4.3
    body = (await _call(app, "GET", "/circle")).json()
    [p] = body["people"]
    assert p["name"] == "Mette"
    assert p["typical_gap_days"] == 14
    assert p["ratio"] == pytest.approx(4.29, abs=0.01)
    assert p["person_id"] is None
    assert p["birthday_id"] is not None


async def test_only_overdue_unless_all(app: FastAPI, session: Session) -> None:
    _birthday(session, "Mette")
    _birthday(session, "Lars")
    _meet(session, "Mette", last_days_ago=60)
    _meet(session, "Lars", last_days_ago=5)
    assert [p["name"] for p in (await _call(app, "GET", "/circle")).json()["people"]] == ["Mette"]
    everyone = (await _call(app, "GET", "/circle?all=true")).json()["people"]
    assert [p["name"] for p in everyone] == ["Mette", "Lars"]


async def test_muted_person_never_appears(app: FastAPI, session: Session) -> None:
    bid = _birthday(session, "Mette")
    _meet(session, "Mette", last_days_ago=60)
    created = await _call(
        app, "POST", "/circle/people", json={"name": "Mette", "muted": True, "birthday_id": bid}
    )
    assert created.status_code == 201
    assert (await _call(app, "GET", "/circle?all=true")).json()["people"] == []
    pid = created.json()["id"]
    assert (
        await _call(app, "PATCH", f"/circle/people/{pid}", json={"muted": False})
    ).status_code == 200
    assert len((await _call(app, "GET", "/circle")).json()["people"]) == 1


async def test_alias_and_extra_person(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    for i in range(3):
        at = NOW - timedelta(days=50 + 20 * i)
        event = {"id": f"k{i}", "summary": f"Kaffe m. Pia ({i})", "start": at.isoformat()}
        repo.upsert_record(Record("gcal", "event_history", f"k{i}", event, at))
    session.flush()
    assert (await _call(app, "GET", "/circle?all=true")).json()["people"] == []
    created = await _call(
        app, "POST", "/circle/people", json={"name": "Dorthe", "aliases": ["Pia", " pia "]}
    )
    assert created.json()["aliases"] == ["Pia"]
    [p] = (await _call(app, "GET", "/circle")).json()["people"]
    assert p["name"] == "Dorthe"
    assert p["typical_gap_days"] == 20
    assert p["person_id"] == created.json()["id"]


async def test_target_gap_overrides_the_median(app: FastAPI, session: Session) -> None:
    _meet(session, "Pia", last_days_ago=20, gap=10)
    created = (await _call(app, "POST", "/circle/people", json={"name": "Pia"})).json()
    assert (await _call(app, "GET", "/circle")).json()["people"][0]["ratio"] == 2.0
    patched = await _call(
        app, "PATCH", f"/circle/people/{created['id']}", json={"target_gap_days": 30}
    )
    assert patched.json()["target_gap_days"] == 30
    assert (await _call(app, "GET", "/circle")).json()["people"] == []


async def test_empty_history(app: FastAPI, session: Session) -> None:
    _birthday(session, "Mette")
    assert (await _call(app, "GET", "/circle")).json() == {"people": [], "notes": []}


async def test_people_crud_and_errors(app: FastAPI, session: Session) -> None:
    created = (await _call(app, "POST", "/circle/people", json={"name": "Pia"})).json()
    listed = (await _call(app, "GET", "/circle/people")).json()
    assert [p["name"] for p in listed] == ["Pia"]
    pid = created["id"]
    assert (
        await _call(app, "PATCH", "/circle/people/999", json={"muted": True})
    ).status_code == 404
    bad = await _call(app, "PATCH", f"/circle/people/{pid}", json={"target_gap_days": 0})
    assert bad.status_code == 422
    assert (
        await _call(app, "POST", "/circle/people", json={"name": "X", "birthday_id": 999})
    ).status_code == 422
    assert (await _call(app, "DELETE", f"/circle/people/{pid}")).status_code == 204
    assert (await _call(app, "DELETE", f"/circle/people/{pid}")).status_code == 404


async def test_slots_flag_adds_the_line_and_free_slots(app: FastAPI, session: Session) -> None:
    _birthday(session, "Mette")
    _meet(session, "Mette", last_days_ago=63, gap=21)
    plain = (await _call(app, "GET", "/circle")).json()["people"][0]
    assert plain["line"] is None and plain["free_slots"] == []
    snap = Record("gcal", "event_snapshot", "s", {"events": []}, NOW)
    Repository(session).upsert_record(snap)
    session.flush()
    [p] = (await _call(app, "GET", "/circle?slots=true")).json()["people"]
    assert p["free_slots"] == ["Wednesday evening", "Thursday evening"]
    assert p["line"] == (
        "Mette: 9 weeks, you usually meet every 3. "
        "You are free Wednesday evening and Thursday evening"
    )
