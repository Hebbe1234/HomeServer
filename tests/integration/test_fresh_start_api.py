import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_mcp import connect

MONDAY = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(MONDAY)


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


async def call(app: FastAPI, method: str, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url)


def lapsed_goal(session: Session, name: str = "Run twice a week", last: date | None = None) -> int:
    repo = Repository(session)
    goal = repo.add_goal(
        name, "manual", 100.0, "km", date(2026, 12, 1), date(2027, 1, 31), MONDAY - timedelta(30)
    )
    repo.add_goal_entry(goal.id, 20.0, last or date(2026, 12, 5), None)
    session.flush()
    return goal.id


def lapsed_rhythm(session: Session) -> None:
    repo = Repository(session)
    for n in range(4):
        at = MONDAY - timedelta(days=70 + 42 * n)  # every 42 days, last one 70 days ago
        event = {"id": f"h{n}", "summary": "Haircut", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"h{n}@{at.isoformat()}", event, at))
    session.flush()


async def offer(app: FastAPI) -> dict[str, Any] | None:
    res = await call(app, "GET", "/fresh-start")
    assert res.status_code == 200
    body: dict[str, Any] | None = res.json()["offer"]
    return body


async def test_empty_when_nothing_is_lapsed(app: FastAPI) -> None:
    assert (await call(app, "GET", "/fresh-start")).json() == {"offer": None}


async def test_goal_offer_has_landmark_and_smaller_target(app: FastAPI, session: Session) -> None:
    lapsed_goal(session)
    body = await offer(app)
    assert body is not None
    assert body["kind"] == "goal"
    assert body["name"] == "Run twice a week"
    assert body["restart_target"] == 40.0  # half of the 80 km left
    assert body["landmark"]["date"] == "2026-12-28"
    assert "clean page" in body["message"]


async def test_restart_goal_starts_a_new_window_and_archives_the_old(
    app: FastAPI, session: Session
) -> None:
    old = lapsed_goal(session)
    body = await offer(app)
    assert body is not None
    assert (await call(app, "POST", f"/fresh-start/{body['id']}/restart")).status_code == 204
    repo = Repository(session)
    [new] = repo.list_goals()
    assert new.id != old
    assert (new.name, new.metric, new.unit, new.target) == (
        "Run twice a week",
        "manual",
        "km",
        40.0,
    )
    assert new.period_start == date(2026, 12, 28)
    assert new.period_end == date(2027, 2, 27)  # same length as the old window
    assert repo.get_goal(old).archived  # type: ignore[union-attr]
    assert await offer(app) is None


async def test_restart_twice_is_a_conflict_and_unknown_is_404(
    app: FastAPI, session: Session
) -> None:
    lapsed_goal(session)
    body = await offer(app)
    assert body is not None
    url = f"/fresh-start/{body['id']}"
    assert (await call(app, "POST", f"{url}/restart")).status_code == 204
    assert (await call(app, "POST", f"{url}/restart")).status_code == 409
    assert (await call(app, "POST", f"{url}/drop")).status_code == 409
    assert (await call(app, "POST", "/fresh-start/999999/drop")).status_code == 404


async def test_drop_goal_is_never_offered_again(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    gid = lapsed_goal(session)
    body = await offer(app)
    assert body is not None
    assert (await call(app, "POST", f"/fresh-start/{body['id']}/drop")).status_code == 204
    assert await offer(app) is None
    for _ in range(6):  # the next Mondays and month starts
        clock.advance(timedelta(days=7))
        assert await offer(app) is None
    assert not Repository(session).get_goal(gid).archived  # type: ignore[union-attr]


async def test_rhythm_offer_restart_resets_the_clock(app: FastAPI, session: Session) -> None:
    lapsed_rhythm(session)
    assert (await call(app, "GET", "/rhythms/overdue")).json()["rhythms"] != []
    body = await offer(app)
    assert body is not None
    assert (body["kind"], body["name"]) == ("rhythm", "Haircut")
    assert (await call(app, "POST", f"/fresh-start/{body['id']}/restart")).status_code == 204
    assert (await call(app, "GET", "/rhythms/overdue")).json()["rhythms"] == []
    assert await offer(app) is None


async def test_rhythm_overdue_again_after_the_restart_interval(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    lapsed_rhythm(session)
    body = await offer(app)
    assert body is not None
    await call(app, "POST", f"/fresh-start/{body['id']}/restart")
    clock.advance(timedelta(days=64))  # more than 1.5 intervals after the restart
    assert [r["title"] for r in (await call(app, "GET", "/rhythms/overdue")).json()["rhythms"]] == [
        "Haircut"
    ]


async def test_drop_rhythm_is_never_offered_again(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    lapsed_rhythm(session)
    body = await offer(app)
    assert body is not None
    assert (await call(app, "POST", f"/fresh-start/{body['id']}/drop")).status_code == 204
    for _ in range(4):
        clock.advance(timedelta(days=7))
        assert await offer(app) is None


async def test_offer_shows_the_day_after_and_then_expires(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    lapsed_goal(session)
    first = await offer(app)
    clock.advance(timedelta(days=1))
    again = await offer(app)
    assert first is not None
    assert again is not None
    assert again["id"] == first["id"]
    clock.advance(timedelta(days=1))
    assert await offer(app) is None  # Wednesday: no landmark today or yesterday


async def test_one_offer_a_week(app: FastAPI, session: Session, clock: FixedClock) -> None:
    lapsed_goal(session, "First", date(2026, 12, 5))
    lapsed_goal(session, "Second", date(2026, 12, 6))
    body = await offer(app)
    assert body is not None
    assert body["name"] == "First"
    await call(app, "POST", f"/fresh-start/{body['id']}/drop")
    assert await offer(app) is None  # Second waits, same landmark
    clock.advance(timedelta(days=1))
    assert await offer(app) is None
    clock.advance(timedelta(days=6))  # next Monday
    next_one = await offer(app)
    assert next_one is not None
    assert next_one["name"] == "Second"


async def test_repo_offer_is_idempotent_and_resolves_once(session: Session) -> None:
    repo = Repository(session)
    args = ("goal", "1", "Run", 20, 40.0, "week", date(2026, 12, 28), "Monday", MONDAY)
    a = repo.add_fresh_start_offer(*args)
    b = repo.add_fresh_start_offer(*args)
    assert a.id == b.id
    assert repo.resolve_fresh_start_offer(a.id, "dropped", MONDAY)
    assert not repo.resolve_fresh_start_offer(a.id, "restarted", MONDAY)
    assert [o.status for o in repo.list_fresh_start_offers()] == ["dropped"]


async def test_mcp_tool_reads_without_storing(app: FastAPI, session: Session) -> None:
    async with connect(app) as client:
        empty = await client.call_tool("get_fresh_start", {})
        lapsed_goal(session)
        full = await client.call_tool("get_fresh_start", {})
    assert empty.structured_content == {"offer": None}
    assert full.structured_content is not None
    assert full.structured_content["offer"]["name"] == "Run twice a week"
    assert Repository(session).list_fresh_start_offers() == []


async def test_preview_does_not_store_the_offer(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    lapsed_goal(session)
    commits: list[str] = []  # who committed; the auth log shares this session in tests

    def commit() -> None:
        commits.append(sys._getframe(1).f_code.co_filename)

    monkeypatch.setattr(session, "commit", commit)
    res = await call(app, "GET", "/fresh-start?preview=true")
    assert res.status_code == 200
    assert res.json()["offer"]["name"] == "Run twice a week"
    assert res.json()["offer"]["id"] is None
    assert [name for name in commits if name.endswith("fresh_start.py")] == []
    assert not session.new and not session.dirty
    assert Repository(session).list_fresh_start_offers() == []
