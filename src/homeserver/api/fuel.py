from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import FuelDay, get_fuel
from homeserver.store.repo import Repository

router = APIRouter()


class Day(BaseModel):
    day: date
    dkk_per_liter: float


class Fuel(BaseModel):
    days: list[Day]
    current: Day
    label: str
    as_of: datetime
    stale: bool


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def _day(d: FuelDay) -> Day:
    return Day(day=d.day, dkk_per_liter=d.dkk_per_liter)


@router.get("/fuel")
def fuel(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=60)] = 14,
) -> Fuel:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_fuel(repo, settings, clock, days)
    if result is None:
        raise HTTPException(status_code=404, detail="no fuel price yet")
    return Fuel(
        days=[_day(d) for d in result.days],
        current=_day(result.current),
        label=result.label,
        as_of=result.as_of,
        stale=result.stale,
    )
