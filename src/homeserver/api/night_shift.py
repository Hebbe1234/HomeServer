from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.night_shift import InvalidSince, NightShift, get_night_shift
from homeserver.store.repo import Repository

router = APIRouter()

DEFAULT_WINDOW = timedelta(hours=24)


class ShippedOut(BaseModel):
    kind: Literal["pr", "issue"]
    number: int
    title: str
    at: datetime
    closes: list[int]
    page: str


class NewRecordsOut(BaseModel):
    page: str
    kind: str
    count: int


class RecoveredOut(BaseModel):
    page: str
    error: str
    failed_at: datetime
    recovered_at: datetime


class FailingOut(BaseModel):
    page: str
    error: str
    since: datetime | None = None


class FieldWarningOut(BaseModel):
    source: str
    field: str
    days: int
    baseline: float
    text: str


class ExposureOut(BaseModel):
    client: str
    tool: str
    sensitivity: str
    at: datetime
    text: str


class SkipLineOut(BaseModel):
    agent: str
    ticks: int
    reasons: list[str]
    text: str


class SqueezeOut(BaseModel):
    kind: str
    name: str
    text: str


class NightShiftOut(BaseModel):
    """Empty groups are left out of the response."""

    since: datetime
    until: datetime
    clamped: bool
    shipped: list[ShippedOut] | None = None
    new_records: list[NewRecordsOut] | None = None
    recovered: list[RecoveredOut] | None = None
    failing: list[FailingOut] | None = None
    field_warnings: list[FieldWarningOut] | None = None
    exposure: list[ExposureOut] | None = None
    agent_skips: list[SkipLineOut] | None = None
    squeeze: SqueezeOut | None = None

    @classmethod
    def from_result(cls, r: NightShift) -> "NightShiftOut":
        return cls(
            since=r.since,
            until=r.until,
            clamped=r.clamped,
            shipped=[ShippedOut(**vars(x)) for x in r.shipped] or None,
            new_records=[NewRecordsOut(**vars(x)) for x in r.new_records] or None,
            recovered=[RecoveredOut(**vars(x)) for x in r.recovered] or None,
            failing=[FailingOut(**vars(x)) for x in r.failing] or None,
            field_warnings=[
                FieldWarningOut(
                    source=w.source,
                    field=w.field,
                    days=w.days,
                    baseline=round(w.baseline, 2),
                    text=w.text,
                )
                for w in r.field_warnings
            ]
            or None,
            exposure=[
                ExposureOut(
                    client=t.client, tool=t.tool, sensitivity=t.sensitivity, at=t.at, text=t.text
                )
                for t in r.exposure
            ]
            or None,
            agent_skips=[
                SkipLineOut(agent=k.agent, ticks=k.ticks, reasons=k.reasons, text=k.text)
                for k in r.agent_skips
            ]
            or None,
            squeeze=SqueezeOut(kind=r.squeeze.kind, name=r.squeeze.name, text=r.squeeze.text)
            if r.squeeze
            else None,
        )


def parse_since(raw: str | None, clock: Clock) -> datetime:
    """An ISO instant (a bare date or datetime counts as UTC); default the last 24 hours."""
    if raw is None or not raw.strip():
        return clock.now() - DEFAULT_WINDOW
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("since must be an ISO date or datetime") from None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def build_night_shift(
    repo: Repository, settings: Settings, clock: Clock, raw_since: str | None
) -> dict[str, Any]:
    """The REST body (also used by the MCP tool). Raises ValueError for a bad `since`."""
    try:
        result = get_night_shift(repo, settings, clock, parse_since(raw_since, clock))
    except InvalidSince as exc:
        raise ValueError(str(exc)) from None
    return NightShiftOut.from_result(result).model_dump(mode="json", exclude_none=True)


@router.get("/night-shift", response_model=NightShiftOut, response_model_exclude_none=True)
def night_shift(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    since: Annotated[str | None, Query(description="ISO date or datetime")] = None,
) -> dict[str, Any]:
    """What changed since `since` (default 24 h, at most 14 days back): shipped PRs and issues,
    new records per source and kind, recovered failures and sources failing now."""
    try:
        return build_night_shift(repo, request.app.state.settings, request.app.state.clock, since)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
