from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from homeserver.tripwires import create_tripwire
from tests.helpers import FixedClock
from tests.unit.ics_parse import parse

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


def make_app(database_url: str, session: Session, clock: FixedClock, **extra: object) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        **extra,  # type: ignore[arg-type]
    )
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    return app


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


def seed(session: Session) -> None:
    repo = Repository(session)
    repo.add_person("Mette", 12, 1, 1990, None, NOW)
    repo.add_goal("Read more", "manual", 10, None, date(2026, 1, 1), date(2026, 12, 31), NOW)
    repo.add_goal("Old goal", "manual", 10, None, date(2025, 1, 1), date(2025, 12, 31), NOW)
    payload = {
        "loans": [{"id": "L1", "title": "Private Title", "due": "2026-12-02"}],
        "reservations": [
            {"id": "R1", "title": "Waiting Title", "state": "waiting", "pickup_by": None},
            {"id": "R2", "title": "Ready Title", "state": "ready", "pickup_by": "2026-12-05"},
        ],
    }
    repo.upsert_record(Record("library", "library_snapshot", "x", payload, NOW))
    session.commit()


async def get(app: FastAPI, url: str = "/feed/calendar.ics") -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_feed_serves_events_with_headers_and_hides_titles(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    seed(session)
    app = make_app(database_url, session, clock)
    r = await get(app)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    assert r.headers["cache-control"] == "max-age=900"
    assert "Private Title" not in r.text and "Ready Title" not in r.text
    cal, events = parse(r.text)
    assert cal["X-WR-CALNAME"] == "Hub"
    kinds = sorted(e["UID"].split("-")[0] for e in events)
    assert kinds == ["birthday", "gift", "goal", "loan", "reservation"]
    assert "loan-L1-20261202@homeserver" in {e["UID"] for e in events}
    assert "reservation-R2@homeserver" in {e["UID"] for e in events}
    summaries = {e["SUMMARY"] for e in events}
    assert {"Library: loan due", "Library: reservation ready", "Goal ends: Read more"} <= summaries
    assert "Mette's birthday (36)" in summaries
    app.state.engine.dispose()


async def test_titles_and_filters_follow_the_settings(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    seed(session)
    app = make_app(
        database_url,
        session,
        clock,
        feed_include_titles=True,
        feed_include_birthdays=False,
        feed_include_goals=False,
    )
    _, events = parse((await get(app)).text)
    assert {e["SUMMARY"] for e in events} == {
        "Library: loan due: Private Title",
        "Library: reservation ready: Ready Title",
    }
    app.state.engine.dispose()
    app = make_app(database_url, session, clock, feed_include_library=False, feed_gift_nudge_days=0)
    _, events = parse((await get(app)).text)
    assert all(not e["UID"].startswith(("loan-", "reservation-", "gift-")) for e in events)
    app.state.engine.dispose()


async def test_feed_is_rebuilt_at_most_every_fifteen_minutes_and_uids_are_stable(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    app = make_app(database_url, session, clock)
    empty = await get(app)
    seed(session)
    clock.advance(timedelta(minutes=14))
    assert (await get(app)).text == empty.text
    clock.advance(timedelta(minutes=2))
    rebuilt = await get(app)
    assert rebuilt.text != empty.text
    again = await get(app)
    assert again.text == rebuilt.text
    app.state.engine.dispose()


async def test_fired_tripwire_is_in_the_feed_for_two_weeks(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    repo = Repository(session)
    pred = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 13}
    fresh = create_tripwire(repo, "fresh", pred, False, NOW)
    old = create_tripwire(repo, "old", pred, False, NOW)
    repo.fire_tripwire(fresh.id, NOW - timedelta(days=1), 12.0, timedelta(hours=24))
    repo.fire_tripwire(old.id, NOW - timedelta(days=20), 12.0, timedelta(hours=24))
    session.commit()
    app = make_app(database_url, session, clock)
    text = (await get(app)).text
    assert f"UID:tripwire-{fresh.id}-20261123@homeserver" in text
    assert f"tripwire-{old.id}" not in text
    app.state.engine.dispose()
