import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.api.checkin import get_repo
from homeserver.api.weather import get_repo as sources_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 24, 22, 30, tzinfo=UTC)  # 23:30 in Copenhagen, still the 24th
ROOT = Path(__file__).resolve().parents[2]
PRIVATE_NOTE = "very-private-note-text"


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    app.dependency_overrides[sources_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


async def test_post_stores_and_get_returns(app: FastAPI) -> None:
    r = await call(app, "POST", "/checkin", json={"mood": 4, "energy": 2, "note": "  ok  "})
    assert r.status_code == 201
    assert r.json() == {"date": "2026-11-24", "mood": 4, "energy": 2, "note": "ok"}

    body = (await call(app, "GET", "/checkins")).json()
    assert body["entries"] == [{"date": "2026-11-24", "mood": 4, "energy": 2, "note": "ok"}]
    assert body["today"] == body["entries"][0]


async def test_second_post_same_day_overwrites(app: FastAPI) -> None:
    await call(app, "POST", "/checkin", json={"mood": 4, "energy": 2, "note": "a"})
    await call(app, "POST", "/checkin", json={"mood": 1, "energy": 5})

    entries = (await call(app, "GET", "/checkins")).json()["entries"]
    assert entries == [{"date": "2026-11-24", "mood": 1, "energy": 5, "note": None}]


async def test_backfill_newest_first_and_today_null(app: FastAPI) -> None:
    await call(app, "POST", "/checkin", json={"mood": 3, "energy": 3, "date": "2026-11-20"})
    await call(app, "POST", "/checkin", json={"mood": 5, "energy": 4, "date": "2026-11-22"})

    body = (await call(app, "GET", "/checkins")).json()
    assert [e["date"] for e in body["entries"]] == ["2026-11-22", "2026-11-20"]
    assert body["today"] is None
    narrow = (await call(app, "GET", "/checkins?days=3")).json()["entries"]
    assert [e["date"] for e in narrow] == ["2026-11-22"]


@pytest.mark.parametrize(
    "body",
    [
        {"mood": 0, "energy": 3},
        {"mood": 6, "energy": 3},
        {"mood": 3, "energy": 0},
        {"mood": 3.5, "energy": 3},
        {"mood": "x", "energy": 3},
        {"mood": 3},
        {"mood": 3, "energy": 3, "note": "x" * 201},
        {"mood": 3, "energy": 3, "date": "2026-11-25"},
        {"mood": 3, "energy": 3, "date": "2025-11-01"},
        {"mood": 3, "energy": 3, "date": "nope"},
    ],
)
async def test_invalid_input_is_422(app: FastAPI, body: dict[str, object]) -> None:
    assert (await call(app, "POST", "/checkin", json=body)).status_code == 422
    assert (await call(app, "GET", "/checkins")).json()["entries"] == []


async def test_blank_note_becomes_null_and_limit_edge(app: FastAPI) -> None:
    r = await call(app, "POST", "/checkin", json={"mood": 3, "energy": 3, "note": "   "})
    assert r.json()["note"] is None
    r = await call(app, "POST", "/checkin", json={"mood": 3, "energy": 3, "note": "x" * 200})
    assert r.status_code == 201


async def test_days_validated(app: FastAPI) -> None:
    assert (await call(app, "GET", "/checkins?days=0")).status_code == 422
    assert (await call(app, "GET", "/checkins?days=366")).status_code == 422
    assert (await call(app, "GET", "/checkins?days=365")).status_code == 200


async def test_source_status_never_stale_and_shows_last_entry(app: FastAPI) -> None:
    def checkin(rows: list[dict[str, object]]) -> dict[str, object]:
        return next(s for s in rows if s["source"] == "checkin")

    before = checkin((await call(app, "GET", "/sources")).json())
    assert before["stale"] is False
    assert before["last_success"] is None

    await call(app, "POST", "/checkin", json={"mood": 3, "energy": 3})
    after = checkin((await call(app, "GET", "/sources")).json())
    assert after["stale"] is False
    assert after["last_success"] == "2026-11-24T22:30:00Z"


async def test_note_never_logged(app: FastAPI, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        await call(app, "POST", "/checkin", json={"mood": 3, "energy": 3, "note": PRIVATE_NOTE})
        await call(app, "GET", "/checkins")
    assert PRIVATE_NOTE not in caplog.text


def test_grafana_view_hides_the_note(session: Session) -> None:
    script = (ROOT / "deploy" / "grafana-view.sql").read_text()
    sql = re.sub(r"--.*", "", script)  # comments may hold semicolons
    match = re.search(r"CREATE OR REPLACE VIEW grafana_records AS.*?;", sql, flags=re.DOTALL)
    assert match
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "checkin", "checkin", "2026-11-24", {"mood": 4, "energy": 2, "note": PRIVATE_NOTE}, NOW
        )
    )
    session.flush()

    session.execute(text(match.group(0).replace("grafana_records", "grafana_records_test")))
    payload = session.execute(
        text("SELECT payload::text FROM grafana_records_test WHERE source = 'checkin'")
    ).scalar_one()
    assert PRIVATE_NOTE not in payload
    assert "note" not in payload
    assert '"mood": 4' in payload
