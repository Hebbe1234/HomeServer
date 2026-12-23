from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import FieldFillRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


@pytest.fixture
def seeded(session: Session) -> Session:
    repo = Repository(session)
    t = NOW - timedelta(hours=3)
    pr = {"number": 7, "title": "Add night shift", "merged_at": t.isoformat(), "closes": [706]}
    repo.upsert_record(Record("github", "pull_request", "7", pr, t))
    repo.upsert_record(Record("ynab", "transaction", "s", {"amount": 1}, t))
    repo.upsert_record(Record("ynab", "transaction", "old", {"amount": 2}, NOW - timedelta(days=3)))
    repo.mark_error("garmin", NOW - timedelta(hours=6), "HTTP 500")
    repo.mark_success("garmin", NOW - timedelta(hours=5))
    repo.mark_error("ynab", NOW - timedelta(hours=1), "down")
    session.flush()
    return session


async def get(app: FastAPI, query: str = "") -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(f"/night-shift{query}")


async def test_groups(database_url: str, seeded: Session) -> None:
    app = _app(database_url, seeded)
    response = await get(app, "?since=2026-12-01T00:00:00Z")
    app.state.engine.dispose()
    body = response.json()
    assert response.status_code == 200
    assert body["shipped"] == [
        {
            "kind": "pr",
            "number": 7,
            "title": "Add night shift",
            "at": "2026-12-01T05:00:00Z",
            "closes": [706],
            "page": "github",
        }
    ]
    counts = {(n["page"], n["kind"]): n["count"] for n in body["new_records"]}
    assert counts == {("github", "pull_request"): 1, ("ynab", "transaction"): 1}
    assert [r["page"] for r in body["recovered"]] == ["garmin"]
    assert body["recovered"][0]["error"] == "HTTP 500"
    assert [f["page"] for f in body["failing"]] == ["ynab"]


async def test_empty_groups_are_omitted(database_url: str, session: Session) -> None:
    app = _app(database_url, session)
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert set(body) == {"since", "until", "clamped"}


async def test_old_since_is_clamped(database_url: str, session: Session) -> None:
    app = _app(database_url, session)
    body = (await get(app, "?since=2020-01-01")).json()
    app.state.engine.dispose()
    assert body["clamped"] is True and body["since"].startswith("2026-11-17T08:00")


@pytest.mark.parametrize("since", ["2027-01-01", "nonsense"])
async def test_bad_since_is_422(database_url: str, session: Session, since: str) -> None:
    app = _app(database_url, session)
    response = await get(app, f"?since={since}")
    app.state.engine.dispose()
    assert response.status_code == 422


async def test_field_warnings_listed_when_a_field_went_empty(
    database_url: str, session: Session
) -> None:
    for back in range(1, 35):
        session.add(
            FieldFillRow(
                source="garmin",
                field="resting_hr",
                day=date(2026, 12, 1) - timedelta(days=back),
                filled=0 if back <= 3 else 97,
                total=100,
            )
        )
    session.flush()
    app = _app(database_url, session)
    body = (await get(app)).json()
    app.state.engine.dispose()
    [w] = body["field_warnings"]
    assert w["text"] == "garmin: resting_hr empty for 3 days, was 97% filled"
    assert w["source"] == "garmin"


async def test_agent_skips_give_one_line_and_no_new_records_row(
    database_url: str, session: Session
) -> None:
    repo = Repository(session)
    for i, cls in enumerate(["swap", "swap", "memory"]):
        at = NOW - timedelta(hours=i + 1)
        payload = {"agent": "autopilot", "at": at.isoformat(), "level": "red", "reason_class": cls}
        repo.upsert_record(Record("agent_runs", "agent_skip", f"autopilot|{at}", payload, at))
    session.flush()
    app = _app(database_url, session)
    body = (await get(app)).json()
    app.state.engine.dispose()
    assert [x["text"] for x in body["agent_skips"]] == ["autopilot skipped 3 ticks: swap, memory"]
    assert "new_records" not in body


def _swap_series(session: Session, pct: float, hours: int = 8, end: datetime = NOW) -> None:
    repo = Repository(session)
    for h in range(hours):
        at = end - timedelta(hours=h)
        used = int(4_000_000_000 * pct / 100)
        payload = {"swap_total_bytes": 4_000_000_000, "swap_used_bytes": used}
        repo.upsert_record(Record("squeeze", "pressure", at.isoformat(), payload, at))
    session.flush()


async def test_healthy_box_has_no_squeeze_line(database_url: str, session: Session) -> None:
    _swap_series(session, 20)
    app = _app(database_url, session)
    response = await get(app, "?since=2026-12-01T00:00:00Z")
    app.state.engine.dispose()

    assert "squeeze" not in response.json()


async def test_new_swap_squeeze_gets_a_line(database_url: str, session: Session) -> None:
    _swap_series(session, 90)
    app = _app(database_url, session)
    response = await get(app, "?since=2026-12-01T00:00:00Z")
    app.state.engine.dispose()

    squeeze = response.json()["squeeze"]
    assert squeeze["kind"] == "swap"
    assert "swap above 80% for 6 h" in squeeze["text"]


async def test_squeeze_that_was_already_there_is_not_repeated(
    database_url: str, session: Session
) -> None:
    _swap_series(session, 90, hours=40)  # high for the whole window, also at `since`
    app = _app(database_url, session)
    response = await get(app, "?since=2026-12-01T04:00:00Z")
    app.state.engine.dispose()

    assert "squeeze" not in response.json()
