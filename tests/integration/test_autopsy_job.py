from datetime import UTC, date, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.autopsy_job import SOURCE, load_verdicts, run_autopsy
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.models import McpCallDailyRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2027, 2, 1, 6, 0, tzinfo=UTC)
YAML = """epics:
  - epic: 1
    title: Old
    closed: 2026-12-01
    keys: [{kind: card, name: c1}, {kind: mcp_tool, name: t1}]
  - {epic: 2, title: Young, closed: 2027-01-20, keys: [{kind: mcp_tool, name: t2}]}
  - {epic: 3, title: Dead, closed: 2026-11-01, keys: [{kind: mcp_tool, name: t3}]}
"""


def _seed(session: Session) -> Repository:
    repo = Repository(session)
    repo.add_ui_events(
        {
            (date(2027, 1, 5), "c1", "view", "d"): 25,
            (date(2027, 1, 6), "c1", "tap", "d"): 4,
            (date(2026, 11, 1), "c1", "view", "d"): 500,  # outside the 30-day window
        }
    )
    session.add(
        McpCallDailyRow(
            day=date(2027, 1, 10),
            token_name="a",  # noqa: S106
            tool="t1",
            sensitivity="low",
            calls=1,
            errors=0,
            rows=0,
            bytes=0,
        )
    )
    session.add(
        McpCallDailyRow(
            day=date(2027, 1, 3),
            token_name="b",  # noqa: S106
            tool="t2",
            sensitivity="low",
            calls=50,
            errors=0,
            rows=0,
            bytes=0,
        )
    )
    session.flush()
    return repo


def test_verdicts_only_for_epics_older_than_30_days(session: Session) -> None:
    repo = _seed(session)
    assert run_autopsy(repo, FixedClock(NOW), YAML, "UTC") == 2
    by_epic = {v.epic: v for v in load_verdicts(repo)}
    assert set(by_epic) == {1, 3}
    # card c1 keeps (25 views, 4 taps); tool t1 has one call: epic keeps if any key keeps
    assert by_epic[1].label == "keep"
    assert {k.name: k.label for k in by_epic[1].keys} == {"c1": "keep", "t1": "unused"}
    assert by_epic[3].label == "unused"


def test_rerun_overwrites_and_is_idempotent(session: Session) -> None:
    repo = _seed(session)
    run_autopsy(repo, FixedClock(NOW), YAML, "UTC")
    run_autopsy(repo, FixedClock(NOW), YAML, "UTC")
    assert len(repo.list_records(SOURCE, "verdict")) == 2


def test_no_data_is_too_early(session: Session) -> None:
    repo = Repository(session)
    text = "epics:\n  - {epic: 9, title: X, closed: 2026-01-01, keys: [{kind: card, name: z}]}\n"
    run_autopsy(repo, FixedClock(NOW), text, "UTC")
    (v,) = load_verdicts(repo)
    assert v.label == "too_early"  # nothing was ever recorded


def _app(database_url: str, session: Session, admin: bool) -> FastAPI:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        admin_token="tok" if admin else None,  # type: ignore[arg-type]
        allowed_hosts="testserver,localhost",
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


async def _get(app: FastAPI, token: str | None) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    headers = {"X-Admin-Token": token} if token else {}
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/autopsy", headers=headers)


async def test_api_requires_admin_token(database_url: str, session: Session) -> None:
    repo = _seed(session)
    run_autopsy(repo, FixedClock(NOW), YAML, "UTC")
    app = _app(database_url, session, admin=True)
    assert (await _get(app, None)).status_code == 401
    assert (await _get(app, "wrong")).status_code == 401
    ok = await _get(app, "tok")
    app.state.engine.dispose()
    assert ok.status_code == 200
    body = ok.json()
    assert [v["epic"] for v in body["verdicts"]] == [1, 3]
    assert body["verdicts"][0]["label"] == "keep"


async def test_api_404_without_configured_token(database_url: str, session: Session) -> None:
    app = _app(database_url, session, admin=False)
    response = await _get(app, "tok")
    app.state.engine.dispose()
    assert response.status_code == 404
