from datetime import UTC, date, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import NoveltySnapshotRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)  # Friday
MONDAY = date(2026, 11, 30)


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _snapshots(session: Session, weeks: int, new: int = 1, distinct: int = 20) -> None:
    for i in range(weeks):
        session.add(
            NoveltySnapshotRow(
                week_start=MONDAY - timedelta(weeks=i),
                domain="calendar",
                index=new / distinct,
                new=new,
                distinct=distinct,
            )
        )
    session.flush()


def _event(session: Session, key: str, title: str, days: int) -> None:
    start = NOW + timedelta(days=days)
    Repository(session).upsert_record(
        Record(
            "whats_on",
            "event",
            key,
            {
                "kind": "concert",
                "title": title,
                "venue": "Nordkraft",
                "start": start.isoformat(),
                "end": None,
                "url": None,
                "provider": "p",
            },
            NOW,
        )
    )


async def _get(app: FastAPI) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get("/novelty")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


async def test_novelty_is_unknown_without_snapshots(database_url: str, session: Session) -> None:
    body = await _get(_app(database_url, session))
    assert body["status"] == "unknown"
    assert body["note"] is None and body["line"] is None


async def test_novelty_has_line_but_no_note_for_two_low_weeks(
    database_url: str, session: Session
) -> None:
    _snapshots(session, 2)
    _event(session, "e1", "A Concert", 2)
    body = await _get(_app(database_url, session))
    assert body["status"] == "ok"
    assert body["index"] == 0.05
    assert body["stalest"] == "calendar"
    assert body["line"] == (
        "Novelty index 0.05 (1 is all new); stalest: 1 of 20 calendar items were new "
        "in the last 30 days"
    )
    assert body["low_weeks"] == 2
    assert body["note"] is None and body["nudge"] is None
    assert body["domains"] == [{"domain": "calendar", "index": 0.05, "new": 1, "distinct": 20}]


async def test_novelty_note_and_one_nudge_after_three_low_weeks(
    database_url: str, session: Session
) -> None:
    _snapshots(session, 3, new=0)
    _event(session, "e1", "Later Concert", 5)
    _event(session, "e2", "Soon Concert", 2)
    _event(session, "e3", "Far Concert", 40)
    body = await _get(_app(database_url, session))
    assert body["note"] == (
        "Novelty has been low for 3 weeks. Novelty index 0.00 (1 is all new); "
        "stalest: 0 new calendar items in 3 weeks"
    )
    nudge = body["nudge"]
    assert isinstance(nudge, dict)
    assert nudge["title"] == "Soon Concert" and nudge["venue"] == "Nordkraft"


async def test_novelty_note_without_nudge_when_whats_on_is_empty(
    database_url: str, session: Session
) -> None:
    _snapshots(session, 3, new=0)
    body = await _get(_app(database_url, session))
    assert body["note"] is not None and body["nudge"] is None


async def test_novelty_is_stale_after_two_weeks_without_a_snapshot(
    database_url: str, session: Session
) -> None:
    session.add(
        NoveltySnapshotRow(
            week_start=MONDAY - timedelta(weeks=3), domain="films", index=0.0, new=0, distinct=3
        )
    )
    session.flush()
    body = await _get(_app(database_url, session))
    assert body["status"] == "stale" and body["line"] is None
