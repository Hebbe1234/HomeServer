from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.engine import (
    MAX_LIMIT,
    AgentRunIn,
    AgentSkipIn,
    LampIn,
    McpCallIn,
    ShipIn,
    SourceRunIn,
    clamp_limit,
    engine_events,
    lamp_state,
    next_run,
    vitals,
)
from homeserver.queries import get_source_statuses
from homeserver.sources.base import SourceRegistry
from homeserver.store.models import AgentShipEventRow, McpCallRow, RecordRow, SourceRunRow
from homeserver.store.repo import Repository

router = APIRouter()


class EngineEventOut(BaseModel):
    id: str
    at: datetime
    kind: str
    label: str
    detail: str
    ok: bool


class EngineEventsOut(BaseModel):
    events: list[EngineEventOut]


def _cursor_time(before: str) -> datetime:
    try:
        return datetime.fromtimestamp(int(before.split(".", 1)[0]) / 1_000_000, tz=UTC)
    except (ValueError, OverflowError, OSError):
        raise HTTPException(status_code=422, detail="bad cursor") from None


def _agent_dt(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


@router.get("/engine/events", response_model=EngineEventsOut)
def engine_events_route(
    repo: Annotated[Repository, Depends(get_repo)],
    before: Annotated[
        str | None, Query(description="id of the last event of the page before")
    ] = None,
    limit: Annotated[int, Query(ge=1)] = 40,
) -> dict[str, Any]:
    """What the hub did lately, newest first: source runs, MCP calls, agent runs and merges."""
    n = clamp_limit(min(limit, MAX_LIMIT))
    s = repo.session
    # An event is at or before its cursor time; `<=` keeps ties, the merger drops the rest.
    cut = _cursor_time(before) if before is not None else None
    src_q = select(SourceRunRow).order_by(SourceRunRow.started_at.desc()).limit(n)
    mcp_q = select(McpCallRow).order_by(McpCallRow.at.desc()).limit(n)
    rec_q = select(RecordRow).where(RecordRow.source == "agent_runs")
    ship_q = select(AgentShipEventRow).order_by(AgentShipEventRow.occurred_at.desc()).limit(n)
    if cut is not None:
        src_q = src_q.where(SourceRunRow.started_at <= cut)
        mcp_q = mcp_q.where(McpCallRow.at <= cut)
        rec_q = rec_q.where(RecordRow.observed_at <= cut)
        ship_q = ship_q.where(AgentShipEventRow.occurred_at <= cut)
    runs: list[AgentRunIn] = []
    skips: list[AgentSkipIn] = []
    for kind, bucket in (("agent_run", 0), ("agent_skip", 1)):
        rows = s.scalars(
            rec_q.where(RecordRow.kind == kind).order_by(RecordRow.observed_at.desc()).limit(n)
        )
        for r in rows:
            p = r.payload
            if bucket == 0:
                runs.append(
                    AgentRunIn(
                        r.external_id,
                        r.observed_at,
                        str(p.get("agent", "")),
                        _agent_dt(p.get("end")),
                        int(p["exit_code"]) if p.get("exit_code") is not None else None,
                    )
                )
            else:
                skips.append(
                    AgentSkipIn(
                        r.external_id,
                        r.observed_at,
                        str(p.get("agent", "")),
                        str(p.get("reason_class", "")),
                    )
                )
    events = engine_events(
        [
            SourceRunIn(x.id, x.started_at, x.source, x.ok, x.records, x.backfill)
            for x in s.scalars(src_q)
        ],
        [
            McpCallIn(x.id, x.at, x.tool, x.token_name, x.rows, x.duration_ms, x.ok)
            for x in s.scalars(mcp_q)
        ],
        runs,
        skips,
        [ShipIn(x.kind, x.number, x.occurred_at) for x in s.scalars(ship_q)],
        before=before,
        limit=n,
    )
    return {"events": events}


class LampOut(BaseModel):
    name: str
    state: Literal["up", "idle", "stale", "failing"]
    last_ok_at: datetime | None


class VitalsOut(BaseModel):
    disk_free_gb: float | None
    mem_used_pct: float | None
    load1: float | None


class NextRunOut(BaseModel):
    source: str
    at: datetime


class EngineLampsOut(BaseModel):
    sources: list[LampOut]
    vitals: VitalsOut | None
    next_run: NextRunOut | None


@router.get("/engine/lamps", response_model=EngineLampsOut)
def engine_lamps(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """One lamp per source, the box vitals and the next scheduled fetch."""
    clock: Clock = request.app.state.clock
    registry: SourceRegistry = request.app.state.registry
    sources = registry.all()
    lamps = [
        LampIn(
            s.source,
            src.interval_minutes,
            bool(getattr(src, "manual", False)),
            s.last_success,
            s.last_attempt,
            s.last_error,
            s.stale,
        )
        for src, s in zip(sources, get_source_statuses(repo, clock, sources), strict=True)
    ]
    latest = repo.latest_record("server", "metrics")
    return {
        "sources": [
            {"name": x.name, "state": lamp_state(x), "last_ok_at": x.last_success} for x in lamps
        ],
        "vitals": vitals(latest.payload if latest else None),
        "next_run": next_run(lamps, clock.now()),
    }
