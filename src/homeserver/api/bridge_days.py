import datetime as dt
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.bridgedays import BridgeDay, bridge_text, day_line, horizon, upcoming_bridge_days
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.daykind import holidays_for_years
from homeserver.store.repo import Repository

router = APIRouter()


class BridgeDayOut(BaseModel):
    date: dt.date
    days_off: int  # consecutive days off if this day is taken off
    block_start: dt.date
    block_end: dt.date
    text: str  # "Fri 14 May is a bridge day: take it off and get 4 days"
    calendar_checked: bool  # False beyond the synced calendar window (treated as free)

    @classmethod
    def from_result(cls, b: BridgeDay) -> "BridgeDayOut":
        return cls(
            date=b.day,
            days_off=b.days_off,
            block_start=b.block_start,
            block_end=b.block_end,
            text=bridge_text(b),
            calendar_checked=b.calendar_checked,
        )


class BridgeDays(BaseModel):
    line: str | None  # the best bridge day within 8 weeks; None hides the Day-screen line
    days: list[BridgeDayOut]  # next 12 months, most days off first


async def build_bridge_days(repo: Repository, settings: Settings, clock: Clock) -> BridgeDays:
    now = clock.now()
    first, last = horizon(settings, clock)
    years = list(range((first - dt.timedelta(days=1)).year, (last + dt.timedelta(days=1)).year + 1))
    async with httpx.AsyncClient() as client:
        holidays = await holidays_for_years(repo.session, client, years, now)
    repo.session.commit()
    today, found = upcoming_bridge_days(repo, settings, clock, holidays)
    return BridgeDays(
        line=day_line(found, today), days=[BridgeDayOut.from_result(b) for b in found]
    )


@router.get("/calendar/bridge-days")
async def calendar_bridge_days(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> BridgeDays:
    """Bridge days (klemmedage) of the next 12 months that are free in the calendar, most days
    off first. `line` is the best one within 8 weeks (null when none)."""
    return await build_bridge_days(repo, request.app.state.settings, request.app.state.clock)
