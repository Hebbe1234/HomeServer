from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from homeserver.api.weather import get_repo
from homeserver.ark import old_zim_notes
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.field_warnings import FieldWarning, get_field_warnings
from homeserver.gaps import DayCoverage, Run, State, coverage, expected_per_day
from homeserver.queries import SourceStatusResult, get_source_statuses
from homeserver.sources.base import Source, SourceRegistry, is_replayable
from homeserver.store.repo import Repository

router = APIRouter()


class FieldWarningOut(BaseModel):
    field: str
    days: int
    baseline: float
    text: str

    @classmethod
    def from_warning(cls, w: FieldWarning) -> "FieldWarningOut":
        return cls(field=w.field, days=w.days, baseline=round(w.baseline, 2), text=w.text)


class SourceStatusOut(BaseModel):
    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None
    stale: bool
    # Only set (so only present in the body) while a field has quietly gone empty.
    field_warnings: list[FieldWarningOut] = Field(default_factory=list)
    # Only set while the source has something to flag (Ark: a zim older than 90 days).
    notes: list[str] = Field(default_factory=list)

    @classmethod
    def from_result(
        cls,
        result: SourceStatusResult,
        warnings: Sequence[FieldWarning] = (),
        notes: Sequence[str] = (),
    ) -> "SourceStatusOut":
        extra: dict[str, Any] = {}
        if warnings:
            extra["field_warnings"] = [FieldWarningOut.from_warning(w) for w in warnings]
        if notes:
            extra["notes"] = list(notes)
        return cls(
            source=result.source,
            last_success=result.last_success,
            last_error=result.last_error,
            last_attempt=result.last_attempt,
            stale=result.stale,
            **extra,
        )


def build_source_statuses(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> list[SourceStatusOut]:
    """Fetch health per source, with `field_warnings` on those whose fields quietly went empty."""
    by_source: dict[str, list[FieldWarning]] = {}
    for w in get_field_warnings(repo, settings, clock):
        by_source.setdefault(w.source, []).append(w)
    results = get_source_statuses(repo, clock, sources)
    notes: dict[str, list[str]] = {}
    if any(r.source == "ark" for r in results):
        today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
        notes["ark"] = old_zim_notes(repo.list_records("ark", "book"), today)
    return [
        SourceStatusOut.from_result(r, by_source.get(r.source, ()), notes.get(r.source, ()))
        for r in results
    ]


@router.get("/sources", response_model=list[SourceStatusOut], response_model_exclude_unset=True)
def list_sources(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[SourceStatusOut]:
    registry: SourceRegistry = request.app.state.registry
    clock: Clock = request.app.state.clock
    settings: Settings = request.app.state.settings
    return build_source_statuses(repo, settings, clock, registry.all())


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
    covered: list[tuple[Source, bool, list[DayCoverage]]] = []
    for source in sources:
        if getattr(source, "manual", False):  # user-fed: no runs to expect
            continue
        runs = [Run(r.started_at, r.ok, r.backfill) for r in repo.list_runs(source.name, since)]
        replayable = bool(is_replayable(source))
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
        covered.append((source, replayable, cov))
    # Start on the first day any source has data; earlier days are all unknown and only noise.
    skip = min(
        (next((i for i, d in enumerate(c) if d.state != "unknown"), days) for _, _, c in covered),
        default=0,
    )
    if skip >= days:  # nothing logged anywhere yet: keep the full range
        skip = 0
    out: list[SourceGapsOut] = []
    for source, replayable, cov in covered:
        shown = cov[skip:]
        counts: dict[str, int] = {}
        for d in shown:
            counts[d.state] = counts.get(d.state, 0) + 1
        out.append(
            SourceGapsOut(
                source=source.name,
                replayable=replayable,
                days=[DayOut.from_day(d) for d in shown],
                counts=counts,
            )
        )
    return GapsOut(days=days - skip, sources=out).model_dump(mode="json")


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
