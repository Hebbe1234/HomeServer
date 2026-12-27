from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.person_card import find_person, person_card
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


async def _get(app: FastAPI, path: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.get(path)


def _settings() -> Settings:
    return Settings(database_url="x", home_lat=55.68, home_lon=12.57)


def test_full_card(session: Session) -> None:
    repo = Repository(session)
    p = repo.add_person("Mette Hansen", 12, 20, 1990, "likes tea", NOW)
    repo.add_gift_idea(p.id, "Teapot", NOW)
    done = repo.add_gift_idea(p.id, "Scarf", NOW)
    repo.mark_gift_idea_done(done.id)
    _meet(session, "Mette", last_days_ago=20)
    found = find_person(repo, name="mette")
    assert found is not None
    card = person_card(repo, _settings(), FixedClock(NOW), found)
    assert card.name == "Mette"
    assert card.birthday is not None
    assert card.birthday.next_date == date(2026, 12, 20)
    assert card.birthday.days_until == 11
    assert card.birthday.turning == 36
    assert card.birthday.notes == "likes tea"
    assert card.gift_ideas == ["Teapot"]
    assert card.circle is not None
    assert card.circle.count == 4
    assert card.circle.typical_gap_days == 14
    assert card.circle.last_seen == date(2026, 11, 19)
    assert card.recent_events is not None
    assert len(card.recent_events) == 3
    assert card.recent_events[0].day == date(2026, 11, 19)


def test_birthday_only_person_gets_card(session: Session) -> None:
    repo = Repository(session)
    repo.add_person("Lars", 1, 5, None, None, NOW)
    found = find_person(repo, name="Lars")
    assert found is not None
    card = person_card(repo, _settings(), FixedClock(NOW), found)
    assert card.birthday is not None
    assert card.birthday.turning is None
    assert card.circle is None
    assert card.gift_ideas is None
    assert card.recent_events is None


def test_circle_only_person_is_minimal(session: Session) -> None:
    repo = Repository(session)
    c = repo.add_circle_person(
        "Pia", aliases=[], muted=False, target_gap_days=None, birthday_id=None
    )
    found = find_person(repo, circle_id=c.id)
    assert found is not None
    card = person_card(repo, _settings(), FixedClock(NOW), found)
    assert card.name == "Pia"
    assert card.person_id == c.id
    assert card.birthday is None and card.circle is None
    assert card.gift_ideas is None and card.recent_events is None


def test_alias_events_and_unknown_and_muted(session: Session) -> None:
    repo = Repository(session)
    c = repo.add_circle_person(
        "Pia", aliases=["Piaa"], muted=False, target_gap_days=None, birthday_id=None
    )
    at = NOW - timedelta(days=3)
    repo.upsert_record(
        Record(
            "gcal",
            "event_history",
            "e1",
            {"id": "e1", "summary": "Kaffe m. Piaa", "start": at.isoformat()},
            at,
        )
    )
    session.flush()
    found = find_person(repo, circle_id=c.id)
    assert found is not None
    card = person_card(repo, _settings(), FixedClock(NOW), found)
    assert card.recent_events is not None
    assert [e.summary for e in card.recent_events] == ["Kaffe m. Piaa"]
    assert find_person(repo, name="Nobody") is None
    assert find_person(repo, circle_id=9999) is None
    repo.update_circle_person(c.id, muted=True)
    assert find_person(repo, circle_id=c.id) is None
    assert find_person(repo, name="Pia") is None


async def test_endpoints(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    c = repo.add_circle_person(
        "Pia", aliases=[], muted=False, target_gap_days=None, birthday_id=None
    )
    bday = repo.add_person("Mette Hansen", 12, 20, None, None, NOW)
    session.flush()
    r = await _get(app, f"/people/{c.id}")
    assert r.status_code == 200
    assert r.json()["name"] == "Pia"
    assert "birthday" not in r.json() or r.json()["birthday"] is None
    r = await _get(app, "/people?name=mette")
    assert r.status_code == 200
    assert r.json()["birthday"]["days_until"] == 11
    r = await _get(app, f"/people?birthday_id={bday.id}")
    assert r.json()["name"] == "Mette"
    assert (await _get(app, "/people/9999")).status_code == 404
    assert (await _get(app, "/people?name=nobody")).status_code == 404
    assert (await _get(app, "/people")).status_code == 422
