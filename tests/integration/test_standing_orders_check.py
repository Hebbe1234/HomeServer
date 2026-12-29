from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo as get_films_repo
from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.standing_orders_check import list_standing_orders, run_check
from homeserver.store.models import CoolingItemRow, TripwireRow
from homeserver.store.repo import Repository
from homeserver.tripwires import create_tripwire
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
PRED = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 12.5}


class Fuel:
    name = "fuel"
    interval_minutes = 60
    max_age_minutes = 120


def verdicts(repo: Repository) -> dict[str, str]:
    return {o.key: o.verdict for o in list_standing_orders(repo)}


def test_stale_source_overdue_orphaned_armed(session: Session) -> None:
    repo = Repository(session)
    settings = Settings(database_url="postgresql:///x", home_lat=55.68, home_lon=12.57)
    clock = FixedClock(NOW)
    wire = create_tripwire(repo, "petrol", PRED, False, NOW)
    gone = create_tripwire(repo, "ghost", PRED, False, NOW)
    session.get(TripwireRow, gone.id).source = "nope"  # type: ignore[union-attr]
    repo.add_cooling_item("Late", 100, None, NOW - timedelta(days=30), 14)
    repo.add_cooling_item("Soon", 100, None, NOW, 14)
    session.flush()

    # fuel never ran: stale; "nope" is not a source at all
    run_check(repo, settings, clock, [Fuel()])
    v = verdicts(repo)
    assert v[f"tripwire:{wire.id}"] == "waiting_on_stale_source"
    assert v[f"tripwire:{gone.id}"] == "orphaned"
    assert sorted(x for k, x in v.items() if k.startswith("cooling-off")) == ["armed", "overdue"]

    # fuel gets fresh: its dependant arms again and `since` moves; other verdicts keep theirs
    clock.advance(timedelta(hours=1))
    repo.mark_success("fuel", clock.now())
    session.flush()
    run_check(repo, settings, clock, [Fuel()])
    o = {x.key: x for x in list_standing_orders(repo)}
    assert o[f"tripwire:{wire.id}"].verdict == "armed"
    assert o[f"tripwire:{wire.id}"].since == clock.now()
    assert o[f"tripwire:{gone.id}"].since == NOW


def test_deleted_owner_row_is_orphaned_and_fulfilled_is_dropped(session: Session) -> None:
    repo = Repository(session)
    settings = Settings(database_url="postgresql:///x", home_lat=55.68, home_lon=12.57)
    clock = FixedClock(NOW)
    deleted = repo.add_cooling_item("Deleted", 100, None, NOW, 14)
    bought = repo.add_cooling_item("Bought", 100, None, NOW, 14)
    session.flush()
    run_check(repo, settings, clock, [])
    assert len(verdicts(repo)) == 2

    repo.set_cooling_outcome(bought.id, "buy", NOW)
    session.delete(session.get(CoolingItemRow, deleted.id))
    session.flush()
    clock.advance(timedelta(days=1))
    run_check(repo, settings, clock, [])
    assert verdicts(repo) == {f"cooling-off:{deleted.id}": "orphaned"}
    # still gone the night after: stays orphaned with its original `since`
    clock.advance(timedelta(days=1))
    run_check(repo, settings, clock, [])
    (o,) = list_standing_orders(repo)
    assert o.since == NOW + timedelta(days=1)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57),
        clock=FixedClock(NOW),
    )
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    app.dependency_overrides[get_films_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def test_endpoint_empty_hub_and_grouped(app: FastAPI, session: Session) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        assert (await http.get("/standing-orders")).json() == {"groups": [], "not_armed": 0}
        repo = Repository(session)
        repo.add_cooling_item("Late", 100, None, NOW - timedelta(days=30), 14)
        session.flush()
        run_check(repo, app.state.settings, FixedClock(NOW), [])
        body = (await http.get("/standing-orders")).json()
    assert [g["kind"] for g in body["groups"]] == ["cooling_off"]
    assert body["groups"][0]["promises"][0]["verdict"] == "overdue"
    assert body["not_armed"] == 1


async def test_endpoint_reflects_an_answer_given_after_the_nightly_check(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    late = repo.add_cooling_item("Late", 100, None, NOW - timedelta(days=30), 14)
    other = repo.add_cooling_item("Other", 100, None, NOW - timedelta(days=30), 14)
    session.flush()
    run_check(repo, app.state.settings, FixedClock(NOW - timedelta(hours=7)), [])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        assert (await http.get("/standing-orders")).json()["not_armed"] == 2
        late_answer = await http.post(f"/cooling-off/{late.id}/answer", json={"answer": "wait"})
        assert late_answer.status_code == 200
        other_answer = await http.post(f"/cooling-off/{other.id}/answer", json={"answer": "drop"})
        assert other_answer.status_code == 200
        body = (await http.get("/standing-orders")).json()
    assert body["not_armed"] == 0
    (promise,) = body["groups"][0]["promises"]
    assert promise["key"] == f"cooling-off:{late.id}"
    assert promise["verdict"] == "armed"
    assert datetime.fromisoformat(promise["next_fire_at"]) > NOW


async def test_reads_use_last_nights_rhythms_without_replaying_the_history(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homeserver import standing_orders

    repo = Repository(session)
    for n in range(4):
        at = NOW - timedelta(days=60 + 42 * n)
        event = {"id": f"h{n}", "summary": "Haircut", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"h{n}@{at.isoformat()}", event, at))
    session.flush()
    run_check(repo, app.state.settings, FixedClock(NOW - timedelta(hours=7)), [])

    calls = []
    monkeypatch.setattr(standing_orders, "get_overdue_rhythms", lambda *a: calls.append(1) or [])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        (group,) = (await http.get("/standing-orders")).json()["groups"]
        assert [p["key"] for p in group["promises"]] == ["rhythm:haircut"]
        assert (await http.post("/rhythms/haircut/mute")).status_code == 204
        assert (await http.get("/standing-orders")).json()["groups"] == []
    assert calls == []
