from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.gaps import DayCoverage, Run, State, coverage, expected_per_day
from homeserver.queries import SourceStatusResult, get_source_statuses
from homeserver.sources.base import Source, SourceRegistry
from homeserver.store.repo import Repository

router = APIRouter()


class SourceStatusOut(BaseModel):
    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: SourceStatusResult) -> "SourceStatusOut":
        return cls(
            source=result.source,
            last_success=result.last_success,
            last_error=result.last_error,
            last_attempt=result.last_attempt,
            stale=result.stale,
        )


@router.get("/sources")
def list_sources(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[SourceStatusOut]:
    registry: SourceRegistry = request.app.state.registry
    clock: Clock = request.app.state.clock
    return [
        SourceStatusOut.from_result(r) for r in get_source_statuses(repo, clock, registry.all())
    ]


# Sources that only observe "now": a missed run cannot be fetched again later.
NON_REPLAYABLE = frozenset({"weather", "fuel", "network", "server", "commute", "space_weather"})
DENSE_MAX_INTERVAL_MINUTES = 15  # sources polled this often also get an hourly grid
MAX_GAP_DAYS = 400  # the run log is pruned beyond this


class DayOut(BaseModel):
    day: str
    state: State
    ok_runs: int
    expected_runs: int
    hours: list[State] | None = None

    @classmethod
    def from_day(cls, d: DayCoverage) -> "DayOut":
        return cls(
            day=d.day.isoformat(),
            state=d.state,
            ok_runs=d.ok_runs,
            expected_runs=d.expected_runs,
            hours=d.hours,
        )


class SourceGapsOut(BaseModel):
    source: str
    replayable: bool
    days: list[DayOut]
    counts: dict[str, int]


class GapsOut(BaseModel):
    days: int
    sources: list[SourceGapsOut]


def build_gaps_body(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    sources: Sequence[Source],
    days: int = 90,
) -> dict[str, Any]:
    """The REST body (also used by the MCP tool): per-day coverage per scheduled source."""
    days = max(1, min(days, MAX_GAP_DAYS))
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    since = (now - timedelta(days=days + 1)).astimezone(tz)
    out: list[SourceGapsOut] = []
    for source in sources:
        if getattr(source, "manual", False):  # user-fed: no runs to expect
            continue
        runs = [Run(r.started_at, r.ok) for r in repo.list_runs(source.name, since)]
        replayable = bool(getattr(source, "replayable", source.name not in NON_REPLAYABLE))
        dense = source.interval_minutes <= DENSE_MAX_INTERVAL_MINUTES
        cov = coverage(
            runs,
            expected_per_day(source.interval_minutes),
            days,
            tz,
            now,
            replayable=replayable,
            dense=dense,
        )
        counts: dict[str, int] = {}
        for d in cov:
            counts[d.state] = counts.get(d.state, 0) + 1
        out.append(
            SourceGapsOut(
                source=source.name,
                replayable=replayable,
                days=[DayOut.from_day(d) for d in cov],
                counts=counts,
            )
        )
    return GapsOut(days=days, sources=out).model_dump(mode="json")


@router.get("/sources/gaps")
def source_gaps(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=MAX_GAP_DAYS)] = 90,
) -> GapsOut:
    """Per source and local day: was the data collected (complete, partial, missing, unknown
    before the first logged run, permanent for gaps that cannot be backfilled)."""
    registry: SourceRegistry = request.app.state.registry
    body = build_gaps_body(
        repo, request.app.state.settings, request.app.state.clock, registry.all(), days
    )
    return GapsOut.model_validate(body)
