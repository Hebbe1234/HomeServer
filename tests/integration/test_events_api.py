from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        google_client_id="cid",
        google_client_secret=SecretStr("secret"),
    )
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _store(session: Session, observed_at: datetime, events: list[dict[str, object]]) -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record("gcal", "event_snapshot", observed_at.isoformat(), {"events": events}, observed_at)
    )
    session.flush()


def _event(event_id: str, start: str, all_day: bool = False) -> dict[str, object]:
    return {
        "id": event_id,
        "summary": f"event {event_id}",
        "start": start,
        "end": start,
        "all_day": all_day,
    }


async def get_events(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/events")


async def test_events_404_when_empty(app: FastAPI) -> None:
    response = await get_events(app)

    assert response.status_code == 404
    assert response.json() == {"detail": "no event data yet"}


async def test_events_fresh_snapshot_with_as_of(app: FastAPI, session: Session) -> None:
    event = _event("1", "2026-11-23T09:00:00+01:00")
    _store(session, T0, [event])

    response = await get_events(app)

    assert response.status_code == 200
    assert response.json() == {"events": [event], "as_of": "2026-11-22T10:00:00Z", "stale": False}


async def test_events_stale_after_max_age(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [_event("1", "2026-11-23")])
    clock.advance(timedelta(minutes=41))  # 46 minutes after as_of, limit is 45

    assert (await get_events(app)).json()["stale"] is True


async def test_events_latest_snapshot_wins(app: FastAPI, session: Session) -> None:
    _store(session, T0 - timedelta(minutes=15), [_event("old", "2026-11-23")])
    _store(session, T0, [_event("new", "2026-11-23")])

    body = (await get_events(app)).json()

    assert [e["id"] for e in body["events"]] == ["new"]


async def test_events_chronological_across_offsets_and_all_day(
    app: FastAPI, session: Session
) -> None:
    _store(
        session,
        T0,
        [
            _event("late", "2026-11-23T12:00:00+01:00"),  # 11:00 UTC
            _event("allday", "2026-11-23", all_day=True),  # midnight
            _event("early", "2026-11-23T09:00:00+00:00"),  # 09:00 UTC
        ],
    )

    body = (await get_events(app)).json()

    assert [e["id"] for e in body["events"]] == ["allday", "early", "late"]


async def test_dossier_endpoint_has_related_and_omits_empty(app: FastAPI, session: Session) -> None:
    from datetime import date

    from homeserver.store.repo import SearchDoc

    repo = Repository(session)
    event = {
        "id": "d1",
        "summary": "Fyrtårn besøg",
        "start": "2026-11-25T18:00:00+01:00",
        "end": "2026-11-25T19:00:00+01:00",
        "all_day": False,
    }
    _store(session, T0, [event])
    repo.sync_search_source("todoist", [SearchDoc("t1", "Køb fyrtårn", "", date(2026, 11, 1))])
    session.flush()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        hit = await client.get("/events/d1/dossier")
        missing = await client.get("/events/nope/dossier")

    assert hit.status_code == 200
    body = hit.json()
    assert body["related"] == [
        {"title": "Køb fyrtårn", "ref": "t1", "day": "2026-11-01", "source": "todoist"}
    ]
    assert "previous" not in body and "birthday" not in body
    assert missing.status_code == 404


async def test_dossier_endpoint_without_hits_has_no_related(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_event("d2", "2026-11-25T18:00:00+01:00")])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/events/d2/dossier")

    assert response.json() == {"event_id": "d2"}


async def test_dossier_endpoint_price_section_only_with_a_tag(
    app: FastAPI, session: Session
) -> None:
    from tests.integration.test_event_dossier import seed_price_history

    seed_price_history(Repository(session))
    session.flush()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        tagged = await client.get("/events/e9/dossier")
        plain = await client.get("/events/h0/dossier")

    assert tagged.json()["price"] == {"median": 300.0, "low": 200.0, "high": 480.0, "samples": 3}
    assert "price" not in plain.json()
