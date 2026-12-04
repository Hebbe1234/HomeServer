from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.core import tokens
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.mcp.exposure_rollup import RETENTION_DAYS, run_exposure_rollup
from homeserver.night_shift import get_night_shift
from homeserver.store.models import McpCallDailyRow, McpCallRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def call(
    repo: Repository,
    at: datetime,
    *,
    token: str = "claude",  # noqa: S107
    tool: str = "get_budget_summary",
    sensitivity: str = "financial",
    ok: bool = True,
    rows: int = 2,
    size: int = 100,
) -> None:
    repo.record_mcp_call(
        at,
        principal_kind="token",
        token_name=token,
        tool=tool,
        sensitivity=sensitivity,
        sources=[],
        rows=rows,
        size=size,
        duration_ms=5,
        args_hash="0" * 64,
        ok=ok,
    )


def daily(session: Session) -> list[tuple[str, str, int, int, int, int]]:
    rows = session.scalars(
        select(McpCallDailyRow).order_by(
            McpCallDailyRow.day, McpCallDailyRow.token_name, McpCallDailyRow.tool
        )
    )
    return [(str(r.day), r.tool, r.calls, r.errors, r.rows, r.bytes) for r in rows]


def test_rollup_groups_per_day_token_tool_and_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    call(repo, NOW - timedelta(hours=1))
    call(repo, NOW - timedelta(hours=2), ok=False, rows=0, size=10)
    call(repo, NOW - timedelta(days=1), tool="get_sleep", sensitivity="health")
    call(repo, NOW - timedelta(hours=1), token="other")  # noqa: S106
    session.flush()
    clock = FixedClock(NOW)
    run_exposure_rollup(repo, clock)
    session.flush()
    first = daily(session)
    assert ("2026-12-04", "get_budget_summary", 2, 1, 2, 110) in first
    assert ("2026-12-03", "get_sleep", 1, 0, 2, 100) in first
    assert len(first) == 3
    run_exposure_rollup(repo, clock)
    run_exposure_rollup(repo, clock)
    session.flush()
    assert daily(session) == first
    call(repo, NOW)  # a late call on a rolled-up day is picked up, not double counted
    session.flush()
    run_exposure_rollup(repo, clock)
    session.flush()
    assert ("2026-12-04", "get_budget_summary", 3, 1, 4, 210) in daily(session)


def test_purge_removes_only_rows_older_than_180_days_and_keeps_the_rollup(
    session: Session,
) -> None:
    repo = Repository(session)
    old = NOW - timedelta(days=RETENTION_DAYS, seconds=1)
    edge = NOW - timedelta(days=RETENTION_DAYS) + timedelta(seconds=1)
    call(repo, old)
    call(repo, edge)
    call(repo, NOW)
    session.flush()
    run_exposure_rollup(repo, FixedClock(NOW))
    session.flush()
    left = session.scalars(select(McpCallRow.at).order_by(McpCallRow.at)).all()
    assert left == [edge, NOW]
    assert sum(r[2] for r in daily(session)) == 3  # the purged call is still counted
    run_exposure_rollup(repo, FixedClock(NOW + timedelta(days=1)))
    session.flush()
    assert sum(r[2] for r in daily(session)) == 3


def test_a_pair_is_noted_once_for_financial_and_health_only(session: Session) -> None:
    repo = Repository(session)
    clock = FixedClock(NOW)
    settings = Settings(database_url="postgresql+psycopg://u:p@h/d", home_lat=1, home_lon=2)
    call(repo, NOW - timedelta(hours=3))
    call(repo, NOW - timedelta(hours=2), tool="get_weather", sensitivity="public")
    call(repo, NOW - timedelta(hours=2), tool="get_sleep", sensitivity="health", token="other")  # noqa: S106
    session.flush()
    run_exposure_rollup(repo, clock)
    session.flush()
    shift = get_night_shift(repo, settings, clock, NOW - timedelta(hours=12))
    assert [(t.client, t.tool) for t in shift.exposure] == [
        ("claude", "get_budget_summary"),
        ("other", "get_sleep"),
    ]
    assert shift.exposure[0].text == "claude first used get_budget_summary (financial data)"
    # The pair keeps calling and the job reruns: later nights have nothing to say.
    call(repo, NOW + timedelta(hours=5))
    session.flush()
    later = FixedClock(NOW + timedelta(days=1))
    run_exposure_rollup(repo, later)
    session.flush()
    again = get_night_shift(repo, settings, later, NOW + timedelta(hours=6))
    assert again.exposure == []
    assert session.scalar(select(func.count()).select_from(McpCallDailyRow)) >= 3


def _app(database_url: str, session: Session) -> tuple[FastAPI, Repository]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        auth_enforce=True,
        trusted_networks="10.0.0.0/24",
    )
    app = create_app(settings, clock=FixedClock(NOW))
    repo = Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield repo

    app.state.open_repo = open_repo
    return app, repo


def _token(repo: Repository, scope: str) -> dict[str, str]:
    new = tokens.generate()
    repo.create_api_token(
        token_id=new.token_id,
        name=scope,
        scope=scope,
        secret_hash=new.secret_hash,
        created_at=NOW,
        expires_at=NOW + timedelta(days=30),
    )
    return {"Authorization": f"Bearer {new.token}"}


async def test_endpoint_needs_the_admin_scope_and_lists_the_rollup(
    database_url: str, session: Session
) -> None:
    app, repo = _app(database_url, session)
    call(repo, NOW - timedelta(hours=1))
    call(repo, NOW - timedelta(days=40), tool="get_sleep", sensitivity="health")
    session.flush()
    run_exposure_rollup(repo, FixedClock(NOW))
    session.flush()
    admin, reader = _token(repo, "admin"), _token(repo, "read")
    transport = httpx.ASGITransport(app=app, client=("203.0.113.9", 5000))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        assert (await c.get("/admin/exposure")).status_code == 401
        assert (await c.get("/admin/exposure", headers=reader)).status_code == 403
        ok = await c.get("/admin/exposure", headers=admin)
        wide = await c.get("/admin/exposure?days=60", headers=admin)
        assert (await c.get("/admin/exposure?days=0", headers=admin)).status_code == 422
    app.state.engine.dispose()
    assert ok.status_code == 200
    assert ok.json()["days"] == [
        {
            "day": "2026-12-04",
            "token": "claude",
            "tool": "get_budget_summary",
            "sensitivity": "financial",
            "calls": 1,
            "errors": 0,
            "rows": 2,
            "bytes": 100,
        }
    ]
    assert len(wide.json()["days"]) == 2
