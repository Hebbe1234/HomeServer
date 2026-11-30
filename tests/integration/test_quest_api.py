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

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)  # a Sunday
FILM_START = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)  # Monday 19:00 at home


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _event(session: Session, title: str, kind: str, venue: str, start: datetime) -> None:
    payload = {
        "kind": kind,
        "title": title,
        "venue": venue,
        "start": start.isoformat(),
        "end": (start + timedelta(hours=2)).isoformat(),
        "url": None,
        "provider": "test",
    }
    Repository(session).upsert_record(
        Record("whats_on", "event", f"{title}-{start.isoformat()}", payload, NOW)
    )
    session.flush()


@pytest.fixture
def events(session: Session) -> None:
    _event(session, "Dune", "film", "Biffen", FILM_START)
    _event(session, "Jazz Night", "concert", "Skraaen", FILM_START + timedelta(days=1))


async def _call(app: FastAPI, method: str, path: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        return await http.request(method, path)


async def test_propose_accept_went(app: FastAPI, events: None) -> None:
    first = (await _call(app, "GET", "/quest")).json()
    assert first["quest"]["status"] == "proposed"
    assert first["quest"]["can_swap"] is True
    assert first["alternative"]["title"] in {"Dune", "Jazz Night"}
    qid = first["quest"]["id"]

    again = (await _call(app, "GET", "/quest")).json()
    assert again["quest"]["id"] == qid  # one open proposal per period

    for _ in range(2):  # idempotent
        accepted = await _call(app, "POST", f"/quest/{qid}/accept")
        assert accepted.status_code == 200
        assert accepted.json()["quest"]["status"] == "accepted"
    for _ in range(2):
        went = await _call(app, "POST", f"/quest/{qid}/went")
        assert went.json()["quest"]["status"] == "went"

    after = (await _call(app, "GET", "/quest")).json()
    assert after["quest"]["status"] == "went"  # no second proposal in the same period


async def test_swap_once_then_409(app: FastAPI, events: None) -> None:
    first = (await _call(app, "GET", "/quest")).json()
    qid = first["quest"]["id"]
    swapped = await _call(app, "POST", f"/quest/{qid}/swap")
    assert swapped.status_code == 200
    new = swapped.json()["quest"]
    assert new["title"] == first["alternative"]["title"]
    assert new["status"] == "proposed"
    assert new["can_swap"] is False
    repeat = await _call(app, "POST", f"/quest/{qid}/swap")  # same swap again: idempotent
    assert repeat.status_code == 200
    assert repeat.json()["quest"]["id"] == new["id"]
    second = await _call(app, "POST", f"/quest/{new['id']}/swap")
    assert second.status_code == 409


async def test_unknown_quest_is_404_and_wrong_state_409(app: FastAPI, events: None) -> None:
    assert (await _call(app, "POST", "/quest/999999/accept")).status_code == 404
    qid = (await _call(app, "GET", "/quest")).json()["quest"]["id"]
    await _call(app, "POST", f"/quest/{qid}/swap")
    assert (await _call(app, "POST", f"/quest/{qid}/accept")).status_code == 409


async def test_nothing_fits(app: FastAPI) -> None:
    body = (await _call(app, "GET", "/quest")).json()
    assert body["quest"] is None
    assert body["reason"]


async def test_auto_stamp_from_matching_calendar_event(
    app: FastAPI, events: None, session: Session, clock: FixedClock
) -> None:
    first = (await _call(app, "GET", "/quest")).json()
    quest = first["quest"]
    await _call(app, "POST", f"/quest/{quest['id']}/accept")
    start = datetime.fromisoformat(quest["starts_at"])
    cal = {
        "id": "c1",
        "summary": f"{quest['title']} with friends",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=2)).isoformat(),
        "all_day": False,
    }
    clock.advance(start - NOW + timedelta(minutes=5))
    Repository(session).upsert_record(
        Record("gcal", "event_snapshot", "s", {"events": [cal]}, clock.now())
    )
    session.flush()
    body = (await _call(app, "GET", "/quest")).json()
    assert body["quest"]["id"] == quest["id"]
    assert body["quest"]["status"] == "went"


async def test_unmarked_quest_expires(app: FastAPI, events: None, clock: FixedClock) -> None:
    quest = (await _call(app, "GET", "/quest")).json()["quest"]
    await _call(app, "POST", f"/quest/{quest['id']}/accept")
    clock.advance(timedelta(days=3))  # Wednesday, event over, no calendar match
    body = (await _call(app, "GET", "/quest")).json()
    assert body["quest"]["id"] == quest["id"]
    assert body["quest"]["status"] == "expired"
    assert body["quest"]["can_swap"] is False
    assert (await _call(app, "POST", f"/quest/{quest['id']}/accept")).status_code == 409


async def test_new_period_proposes_again(
    app: FastAPI, events: None, clock: FixedClock, session: Session
) -> None:
    first = (await _call(app, "GET", "/quest")).json()["quest"]
    clock.advance(timedelta(days=4))  # Thursday: unanswered proposal expires, a new period starts
    _event(session, "Opera", "theatre", "Teatret", NOW + timedelta(days=5, hours=7))
    body = (await _call(app, "GET", "/quest")).json()
    assert body["quest"] is not None
    assert body["quest"]["id"] != first["id"]


async def test_stamps_list_went_quests_with_month_count(
    app: FastAPI, events: None, clock: FixedClock
) -> None:
    empty = (await _call(app, "GET", "/quest/stamps")).json()
    assert empty == {"stamps": [], "month_count": 0}
    qid = (await _call(app, "GET", "/quest")).json()["quest"]["id"]
    await _call(app, "POST", f"/quest/{qid}/accept")
    body = (await _call(app, "GET", "/quest/stamps")).json()
    assert body["stamps"] == []  # accepted is not yet a stamp
    await _call(app, "POST", f"/quest/{qid}/went")
    body = (await _call(app, "GET", "/quest/stamps")).json()
    assert body["month_count"] == 1
    [stamp] = body["stamps"]
    assert stamp["id"] == qid
    assert {"title", "kind", "venue", "starts_at"} <= stamp.keys()
    clock.advance(timedelta(days=40))  # next month: still listed, no longer counted
    later = (await _call(app, "GET", "/quest/stamps")).json()
    assert len(later["stamps"]) == 1
    assert later["month_count"] == 0


def test_migration_adds_one_open_quest_per_period(session: Session) -> None:
    from sqlalchemy.exc import IntegrityError

    from homeserver.store.models import QuestRow

    def row(status: str) -> QuestRow:
        return QuestRow(
            week="2026-11-29",
            event_ref="x",
            title="X",
            starts_at=NOW,
            status=status,
            created_at=NOW,
            detail={},
        )

    session.add_all([row("swapped"), row("expired"), row("proposed")])
    session.flush()
    session.add(row("accepted"))
    with pytest.raises(IntegrityError):
        session.flush()


async def _brief_text(app: FastAPI) -> str:
    response = await _call(app, "GET", "/brief")
    assert response.status_code == 200
    return str(response.json()["text"])


async def test_brief_has_side_quest_line_on_a_quest_day(app: FastAPI, events: None) -> None:
    await _call(app, "GET", "/quest")  # NOW is a Sunday: proposes
    text = await _brief_text(app)
    lines = [x for x in text.splitlines() if x.startswith("Side quest: ")]
    assert lines in (["Side quest: Mon 19:00 Dune"], ["Side quest: Tue 19:00 Jazz Night"])


async def test_brief_has_no_side_quest_without_proposal(app: FastAPI, events: None) -> None:
    assert "Side quest" not in await _brief_text(app)  # the brief never creates a proposal


async def test_brief_has_no_side_quest_on_other_days(
    app: FastAPI, events: None, clock: FixedClock
) -> None:
    await _call(app, "GET", "/quest")
    clock.advance(timedelta(days=2))  # Tuesday
    assert "Side quest" not in await _brief_text(app)


async def test_films_already_seen_and_quests_already_done_are_not_proposed(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    _event(session, "Dune", "film", "Biffen", FILM_START)
    _event(session, "Alien", "film", "Biffen", FILM_START + timedelta(hours=1))
    _event(session, "Jazz Night", "concert", "Skraaen", FILM_START + timedelta(days=1))
    Repository(session).upsert_record(
        Record("letterboxd", "film_watch", "dune", {"title": "Dune", "year": None}, NOW)
    )
    session.flush()
    first = (await _call(app, "GET", "/quest")).json()
    titles = {first["quest"]["title"], first["alternative"]["title"]}
    assert titles == {"Alien", "Jazz Night"}  # the seen film is out

    # Go to Jazz Night; next period it must not come back.
    went = next(q for q in (first["quest"], first["alternative"]) if q["title"] == "Jazz Night")
    if first["quest"]["title"] != "Jazz Night":
        await _call(app, "POST", f"/quest/{first['quest']['id']}/swap")
        went = (await _call(app, "GET", "/quest")).json()["quest"]
    await _call(app, "POST", f"/quest/{went['id']}/went")
    clock.advance(timedelta(days=4))
    _event(session, "Jazz Night", "concert", "Skraaen", NOW + timedelta(days=5, hours=7))
    nxt = (await _call(app, "GET", "/quest")).json()
    assert nxt["quest"] is None  # the only upcoming event was already done
