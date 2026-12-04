from datetime import date, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import DayKind, day_kinds
from homeserver.store.repo import Repository

router = APIRouter()

MAX_DAYS = 366
DEFAULT_DAYS = 31


class DayKindOut(BaseModel):
    date: date
    kind: DayKind  # workday, weekend, holiday or bridge (a workday between a holiday and a weekend)
    holiday_name: str | None  # local name, only for holidays


class DayKinds(BaseModel):
    days: list[DayKindOut]


async def build_day_kinds(
    repo: Repository, settings: Settings, clock: Clock, start: date | None, end: date | None
) -> DayKinds:
    """Kind of each day from `start` (default today) to `end` (default 30 days later), inclusive."""
    now = clock.now()
    first = start or now.astimezone(ZoneInfo(settings.timezone)).date()
    last = end or first + timedelta(days=DEFAULT_DAYS - 1)
    if last < first:
        raise ValueError("to must not be before from")
    if (last - first).days >= MAX_DAYS:
        raise ValueError(f"the range is limited to {MAX_DAYS} days")
    async with httpx.AsyncClient() as client:
        entries = await day_kinds(repo.session, client, first, last, now)
    repo.session.commit()
    return DayKinds(
        days=[DayKindOut(date=e.day, kind=e.kind, holiday_name=e.name) for e in entries]
    )


@router.get("/calendar/day-kinds")
async def calendar_day_kinds(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> DayKinds:
    """Whether each day is a workday, weekend, public holiday or bridge day (klemmedag).

    Danish holidays come from Nager.Date (cached per year, Easter rules when it is down).
    Defaults to the next 31 days; at most 366 days."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        return await build_day_kinds(repo, settings, clock, from_, to)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
