from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import PriceHour, PricesResult, get_prices
from homeserver.store.repo import Repository

router = APIRouter()


class Hour(BaseModel):
    start: datetime
    dkk_per_kwh: float


class Window(BaseModel):
    start: datetime
    end: datetime
    average_dkk_per_kwh: float


class Prices(BaseModel):
    day: date
    hours: list[Hour]
    current: Hour | None
    cheapest: Hour | None
    most_expensive: Hour | None
    window_hours: int
    cheapest_window: Window | None
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: PricesResult) -> "Prices":
        w = result.cheapest_window
        return cls(
            day=result.day,
            hours=[Hour(start=h.start, dkk_per_kwh=h.dkk_per_kwh) for h in result.hours],
            current=_hour(result.current),
            cheapest=_hour(result.cheapest),
            most_expensive=_hour(result.most_expensive),
            window_hours=result.window_hours,
            cheapest_window=Window(
                start=w.start, end=w.end, average_dkk_per_kwh=w.average_dkk_per_kwh
            )
            if w
            else None,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def _hour(h: PriceHour | None) -> Hour | None:
    return Hour(start=h.start, dkk_per_kwh=h.dkk_per_kwh) if h else None


@router.get("/prices")
def prices(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    day: date | None = None,
    window: Annotated[int, Query(ge=1, le=6)] = 3,
    back_hours: Annotated[int | None, Query(ge=1, le=96)] = None,
) -> Prices:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_prices(repo, settings, clock, day, window, back_hours)
    if result is None:
        raise HTTPException(status_code=404, detail="no price data yet")
    return Prices.from_result(result)
