from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.retyped import Pattern
from homeserver.store.models import AdminAuditRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
QUOTE = "make it work on the phone too, with the new layout"


def _app(database_url: str, session: Session, enabled: bool) -> Iterator[FastAPI]:
    settings = Settings(  # type: ignore[call-arg]
        database_url=database_url, home_lat=55.68, home_lon=12.57, retyped_enabled=enabled
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    yield from _app(database_url, session, True)


@pytest.fixture
def off_app(database_url: str, session: Session) -> Iterator[FastAPI]:
    yield from _app(database_url, session, False)


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


def _seed(session: Session, fp: str = "fp1") -> int:
    repo = Repository(session)
    repo.upsert_retyped(
        [Pattern(fp, 3, NOW - timedelta(days=15), NOW - timedelta(days=1), (QUOTE, QUOTE + "!"))],
        NOW,
    )
    session.flush()
    return next(p.id for p in repo.list_retyped() if p.fingerprint == fp)


async def test_list_shows_patterns_without_fingerprint(app: FastAPI, session: Session) -> None:
    pid = _seed(session)
    body = (await call(app, "GET", "/admin/retyped")).json()
    assert len(body) == 1
    assert body[0]["id"] == pid and body[0]["count"] == 3 and body[0]["status"] == "new"
    assert body[0]["quotes"] == [QUOTE, QUOTE + "!"] and body[0]["draft_text"] == QUOTE
    assert "fingerprint" not in body[0]


async def test_accept_returns_the_draft_and_marks_accepted(app: FastAPI, session: Session) -> None:
    pid = _seed(session)
    resp = await call(app, "POST", f"/admin/retyped/{pid}/accept")
    assert resp.status_code == 200 and resp.json() == {"draft_text": QUOTE}
    [row] = (await call(app, "GET", "/admin/retyped")).json()
    assert row["status"] == "accepted" and row["draft_text"] == QUOTE


async def test_edit_changes_the_draft_and_accept_returns_it(app: FastAPI, session: Session) -> None:
    pid = _seed(session)
    edited = await call(
        app, "POST", f"/admin/retyped/{pid}/edit", json={"draft_text": "  Support phones. "}
    )
    assert edited.status_code == 200 and edited.json()["draft_text"] == "Support phones."
    accepted = await call(app, "POST", f"/admin/retyped/{pid}/accept")
    assert accepted.json() == {"draft_text": "Support phones."}


async def test_edit_validation(app: FastAPI, session: Session) -> None:
    pid = _seed(session)
    url = f"/admin/retyped/{pid}/edit"
    assert (await call(app, "POST", url, json={"draft_text": ""})).status_code == 422
    assert (await call(app, "POST", url, json={"draft_text": "x" * 501})).status_code == 422
    assert (await call(app, "POST", url, json={"draft_text": "a", "x": 1})).status_code == 422


async def test_dismissed_pattern_vanishes_and_cannot_be_acted_on(
    app: FastAPI, session: Session
) -> None:
    pid = _seed(session)
    assert (await call(app, "POST", f"/admin/retyped/{pid}/dismiss")).status_code == 204
    assert (await call(app, "GET", "/admin/retyped")).json() == []
    assert (await call(app, "POST", f"/admin/retyped/{pid}/accept")).status_code == 404
    assert (await call(app, "POST", f"/admin/retyped/{pid}/dismiss")).status_code == 404


async def test_unknown_id_is_404(app: FastAPI) -> None:
    for action in ("accept", "dismiss"):
        assert (await call(app, "POST", f"/admin/retyped/99999/{action}")).status_code == 404
    edit = await call(app, "POST", "/admin/retyped/99999/edit", json={"draft_text": "a"})
    assert edit.status_code == 404


async def test_writes_are_audited_without_quote_text(app: FastAPI, session: Session) -> None:
    pid = _seed(session)
    await call(app, "POST", f"/admin/retyped/{pid}/edit", json={"draft_text": "Secret draft"})
    await call(app, "POST", f"/admin/retyped/{pid}/accept")
    await call(app, "POST", f"/admin/retyped/{pid}/dismiss")
    rows = session.scalars(
        select(AdminAuditRow)
        .where(AdminAuditRow.action.like("retyped_%"))
        .order_by(AdminAuditRow.id)
    ).all()
    assert [r.action for r in rows] == ["retyped_edit", "retyped_accept", "retyped_dismiss"]
    assert all(r.previous_labels == [f"retyped:{pid}"] and r.actor == "admin" for r in rows)
    assert not any("Secret" in str(r.previous_labels) for r in rows)


async def test_everything_is_404_while_the_flag_is_off(off_app: FastAPI, session: Session) -> None:
    pid = _seed(session)
    assert (await call(off_app, "GET", "/admin/retyped")).status_code == 404
    for action in ("accept", "dismiss"):
        assert (await call(off_app, "POST", f"/admin/retyped/{pid}/{action}")).status_code == 404
    edit = await call(off_app, "POST", f"/admin/retyped/{pid}/edit", json={"draft_text": "a"})
    assert edit.status_code == 404


async def test_scan_date_is_null_before_the_first_scan(app: FastAPI) -> None:
    resp = await call(app, "GET", "/admin/retyped/scan")
    assert resp.status_code == 200 and resp.json() == {"scanned_at": None}


async def test_scan_date_is_the_latest_scan_even_with_no_patterns(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    repo.upsert_retyped([], NOW - timedelta(days=7))
    repo.upsert_retyped([], NOW)
    resp = await call(app, "GET", "/admin/retyped/scan")
    assert datetime.fromisoformat(resp.json()["scanned_at"]) == NOW


async def test_scan_date_is_404_while_the_flag_is_off(off_app: FastAPI) -> None:
    assert (await call(off_app, "GET", "/admin/retyped/scan")).status_code == 404
