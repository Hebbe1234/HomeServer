from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.api.ui_engagement import get_repo, make_weekly_job
from homeserver.core.config import Settings
from homeserver.errata import record_claim
from homeserver.main import create_app
from homeserver.store.models import ClaimRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)
OLD = TODAY - timedelta(days=60)
RECENT = TODAY - timedelta(days=3)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)  # type: ignore[arg-type]
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def seed(session: Session) -> None:
    Repository(session).add_ui_events(
        {
            (OLD, "dead-card", "view", "d1"): 1,
            (RECENT, "dead-card", "view", "d1"): 15,
            (RECENT, "dead-card", "view", "d2"): 10,
            (OLD, "used", "view", "d1"): 1,
            (RECENT, "used", "view", "d1"): 30,
            (RECENT, "used", "tap", "d1"): 3,
            (OLD, "welfare", "view", "d1"): 1,
            (RECENT, "welfare", "view", "d1"): 40,
            (RECENT, "new-card", "view", "d1"): 40,
        }
    )
    session.commit()


async def call(app: FastAPI, method: str, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.request(method, path)


async def test_engagement_lists_dead_cards(app: FastAPI, session: Session) -> None:
    seed(session)
    r = await call(app, "GET", "/ui-engagement")
    assert r.status_code == 200
    data = r.json()
    assert data["dead"] == ["dead-card"]  # not used, new-card (grace) or welfare (protected)
    assert data["retired"] == []
    by = {c["card"]: c for c in data["cards"]}
    assert by["dead-card"]["views"] == 25
    assert by["used"]["actions"] == 3
    assert by["welfare"]["protected"] and not by["welfare"]["dead"]


async def test_engagement_exposes_note_budget_flag(app: FastAPI) -> None:
    data = (await call(app, "GET", "/ui-engagement")).json()
    assert data["collapse_enabled"] is False
    assert data["note_budget"] == 3
    app.state.settings = app.state.settings.model_copy(
        update={"ui_collapse_enabled": True, "ui_note_budget": 2}
    )
    data = (await call(app, "GET", "/ui-engagement")).json()
    assert data["collapse_enabled"] is True
    assert data["note_budget"] == 2


async def test_retire_restore_and_audit(app: FastAPI, session: Session) -> None:
    seed(session)
    assert (await call(app, "POST", "/ui-engagement/dead-card/retire")).status_code == 204
    assert (await call(app, "POST", "/ui-engagement/dead-card/retire")).status_code == 204
    data = (await call(app, "GET", "/ui-engagement")).json()
    assert data["retired"] == ["dead-card"]
    assert data["dead"] == []  # already retired
    assert next(c for c in data["cards"] if c["card"] == "dead-card")["retired"]
    assert (await call(app, "POST", "/ui-engagement/dead-card/restore")).status_code == 204
    assert (await call(app, "POST", "/ui-engagement/dead-card/restore")).status_code == 204
    assert (await call(app, "GET", "/ui-engagement")).json()["dead"] == ["dead-card"]
    audit = session.execute(text("SELECT action, previous_labels FROM admin_audit ORDER BY id"))
    assert [(a, p) for a, p in audit] == [
        ("ui-retire", ["dead-card"]),
        ("ui-restore", ["dead-card"]),
    ]


async def test_protected_cannot_be_retired(app: FastAPI, session: Session) -> None:
    r = await call(app, "POST", "/ui-engagement/welfare/retire")
    assert r.status_code == 422
    assert Repository(session).list_retired_ui_cards() == []


async def test_bad_card_id_is_rejected(app: FastAPI) -> None:
    assert (await call(app, "POST", "/ui-engagement/Bad_Card/retire")).status_code == 422


async def test_weekly_job_writes_record(session: Session, database_url: str) -> None:
    seed(session)
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)  # type: ignore[arg-type]
    from contextlib import contextmanager

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    await make_weekly_job(settings, open_repo, FixedClock(NOW))()
    rec = Repository(session).latest_record("ui_engagement", "weekly")
    assert rec is not None
    assert rec.external_id == "2026-12-01"
    assert rec.payload["dead"] == ["dead-card"]
    assert {c["card"] for c in rec.payload["cards"]} == {"dead-card", "used", "welfare", "new-card"}


async def test_cards_carry_claim_hit_rate_only_with_enough_graded_claims(
    app: FastAPI, session: Session
) -> None:
    for i in range(10):
        record_claim(session, "sky_tonight", TODAY - timedelta(days=i + 1), {}, "cloud_cover", NOW)
    for i, row in enumerate(session.query(ClaimRow).order_by(ClaimRow.subject_date)):
        row.outcome = "hit" if i % 2 else "miss"
    seed(session)
    by = {c["card"]: c for c in (await call(app, "GET", "/ui-engagement")).json()["cards"]}
    assert by["used"]["claim_hit_rate"] is None
    record_claim(session, "sky_tonight", TODAY - timedelta(days=11), {}, "cloud_cover", NOW)
    Repository(session).add_ui_events({(RECENT, "sky", "view", "d1"): 25})
    by = {c["card"]: c for c in (await call(app, "GET", "/ui-engagement")).json()["cards"]}
    assert by["sky"]["claim_hit_rate"] == 0.5
