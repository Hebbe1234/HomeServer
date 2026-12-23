from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.models import AgentShipEventRow
from homeserver.store.repo import Repository
from tests.integration.test_ship_clock_api import NOW, app, connect, get  # noqa: F401


def seed(session: Session) -> None:
    repo = Repository(session)
    start = NOW - timedelta(hours=3)
    repo.upsert_record(
        Record(
            "agent_runs",
            "agent_run",
            f"autopilot|{start.isoformat()}",
            {
                "agent": "autopilot",
                "start": start.isoformat(),
                "end": (start + timedelta(minutes=30)).isoformat(),
                "exit_code": 0,
            },
            start,
        )
    )
    hour = start.replace(minute=0, second=0, microsecond=0)
    repo.upsert_record(
        Record(
            "claude_usage",
            "usage_hour",
            f"{hour:%Y-%m-%dT%H}|m|HomeServer",
            {
                "input_tokens": 100_000,
                "output_tokens": 100_000,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "message_count": 4,
            },
            hour,
        )
    )
    session.add(
        AgentShipEventRow(
            kind="merged_pr",
            number=7,
            occurred_at=start + timedelta(minutes=20),
            needs_human=False,
        )
    )
    session.flush()


async def test_empty_gives_empty_aggregates(app: FastAPI) -> None:  # noqa: F811
    resp = await get(app, "/agents/yield?days=7")
    assert resp.status_code == 200
    body = resp.json()
    assert body["runs"] == [] and body["agents"] == [] and body["approximate"] is True


async def test_yield_joins_runs_usage_and_events(app: FastAPI, session: Session) -> None:  # noqa: F811
    seed(session)
    body = (await get(app, "/agents/yield?days=7")).json()
    assert len(body["runs"]) == 1
    row = body["runs"][0]
    assert row["agent"] == "autopilot" and row["merged_prs"] == 1 and row["shipped"] == 1
    assert 0 < row["tokens"] <= 200_000
    assert body["agents"][0]["agent"] == "autopilot"
    assert "approximate" in body["note"].lower()


async def test_days_is_validated(app: FastAPI) -> None:  # noqa: F811
    assert (await get(app, "/agents/yield?days=0")).status_code == 422
    assert (await get(app, "/agents/yield?days=400")).status_code == 422


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:  # noqa: F811
    seed(session)
    rest = (await get(app, "/agents/yield?days=28")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_agent_yield", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert result.is_error is False
    assert result.structured_content == rest
    assert tools["get_agent_yield"].annotations is not None
    assert tools["get_agent_yield"].annotations.read_only_hint is True
    assert datetime(2026, 1, 1, tzinfo=UTC) < NOW


async def test_skipped_ticks_counted_per_agent(app: FastAPI, session: Session) -> None:  # noqa: F811
    seed(session)
    repo = Repository(session)
    for h in (1, 2, 3):
        at = NOW - timedelta(hours=h)
        payload = {
            "agent": "autopilot",
            "at": at.isoformat(),
            "level": "red",
            "reason_class": "swap",
        }
        repo.upsert_record(Record("agent_runs", "agent_skip", f"autopilot|{at}", payload, at))
    session.flush()
    body = (await get(app, "/agents/yield?days=7")).json()
    assert body["agents"][0]["skipped_ticks"] == 3
    assert len(body["runs"]) == 1
