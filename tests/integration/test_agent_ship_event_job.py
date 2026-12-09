from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import respx
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.agent_ship_event_job import make_agent_ship_event_job
from homeserver.store.models import AgentShipEventRow, ShipRunRow
from tests.helpers import FixedClock
from tests.integration.test_ship_clock_job import BASE, NOW, _issue, _open_repo, _settings


def _mock(extra_closed: list[Any] | None = None) -> None:
    def issues(request: httpx.Request) -> httpx.Response:
        q = request.url.params
        if q.get("page", "1") != "1":
            return httpx.Response(200, json=[])
        if q.get("labels") == "auto-breakdown":
            return httpx.Response(200, json=[])
        if q.get("state") == "closed":
            return httpx.Response(
                200,
                json=[
                    _issue(1, [], "2026-12-08T10:00:00Z", "2026-12-09T01:00:00Z"),
                    _issue(2, ["needs-human"], "2026-12-08T10:00:00Z", "2026-12-09T02:00:00Z"),
                    _issue(3, ["idea"], "2026-12-01T10:00:00Z", "2026-12-09T02:00:00Z"),
                    *(extra_closed or []),
                ],
            )
        return httpx.Response(200, json=[_issue(10, [], "2026-12-08T00:00:00Z")])

    respx.get(f"{BASE}/issues").mock(side_effect=issues)
    respx.get(f"{BASE}/pulls").mock(
        side_effect=lambda r: httpx.Response(
            200,
            json=[
                {
                    "number": 100,
                    "title": "secret",
                    "body": "Closes #1",
                    "head": {"ref": "feat/issue-1"},
                    "created_at": "2026-12-08T12:00:00Z",
                    "merged_at": "2026-12-09T00:30:00Z",
                    "updated_at": "2026-12-09T00:30:00Z",
                }
            ]
            if r.url.params.get("page", "1") == "1"
            else [],
        )
    )


def _rows(session: Session) -> set[tuple[str, int, bool]]:
    session.expire_all()
    return {(r.kind, r.number, r.needs_human) for r in session.scalars(select(AgentShipEventRow))}


@respx.mock
async def test_job_stores_events_and_is_idempotent(session: Session) -> None:
    _mock()
    job = make_agent_ship_event_job(_settings(), _open_repo(session), FixedClock(NOW))
    await job()
    first = _rows(session)
    await job()
    assert _rows(session) == first
    assert first == {
        ("merged_pr", 100, False),
        ("closed_issue", 1, False),
        ("closed_issue", 2, True),
        ("created_issue", 1, False),
        ("created_issue", 2, True),
        ("created_issue", 3, False),
        ("created_issue", 10, False),
    }
    runs = session.scalars(select(ShipRunRow)).all()
    assert len(runs) == 2 and all(r.ok for r in runs)
    stamp = session.scalars(select(AgentShipEventRow).where(AgentShipEventRow.number == 100)).one()
    assert stamp.occurred_at == datetime(2026, 12, 9, 0, 30, tzinfo=UTC)


@respx.mock
async def test_job_prunes_old_rows_and_keeps_data_on_failure(session: Session, caplog: Any) -> None:
    session.add(
        AgentShipEventRow(
            kind="merged_pr", number=5, occurred_at=NOW - timedelta(days=401), needs_human=False
        )
    )
    session.add(
        AgentShipEventRow(
            kind="merged_pr", number=6, occurred_at=NOW - timedelta(days=100), needs_human=False
        )
    )
    session.commit()
    _mock()
    await make_agent_ship_event_job(_settings(), _open_repo(session), FixedClock(NOW))()
    numbers = {r[1] for r in _rows(session) if r[0] == "merged_pr"}
    assert numbers == {6, 100}
    respx.reset()
    respx.get(f"{BASE}/issues").mock(return_value=httpx.Response(500, text="ghp_topsecret"))
    await make_agent_ship_event_job(_settings(), _open_repo(session), FixedClock(NOW))()
    assert len(_rows(session)) == 8
    runs = session.scalars(select(ShipRunRow).order_by(ShipRunRow.id)).all()
    assert [r.ok for r in runs] == [True, False]
    assert "ghp_topsecret" not in caplog.text


def test_migration_creates_event_table(engine: Engine) -> None:
    assert "agent_ship_event" in inspect(engine).get_table_names()
