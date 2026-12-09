from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.queries import get_ship_clock, get_ship_what_if
from homeserver.ship_clock import ShipClockProjection
from homeserver.store.repo import Repository

router = APIRouter()


class ShipClockOut(BaseModel):
    status: str
    message: str
    hint: str | None
    throughput_per_day: float | None
    queue: int
    stalled_human: int
    days_low: int | None
    days_high: int | None
    finish_from: date | None
    finish_to: date | None
    amber: bool

    @classmethod
    def from_result(cls, result: ShipClockProjection) -> "ShipClockOut":
        return cls(**vars(result))


@router.get("/ship-clock")
def ship_clock(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ShipClockOut:
    clock: Clock = request.app.state.clock
    return ShipClockOut.from_result(get_ship_clock(repo, clock))


class ShipWhatIfOut(BaseModel):
    ideas: int
    before: ShipClockOut
    after: ShipClockOut


@router.get("/ship-clock/what-if")
def ship_clock_what_if(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    ideas: Annotated[int, Query(ge=0, le=100)] = 1,
) -> ShipWhatIfOut:
    """Preview of the band after approving `ideas` ideas; nothing is written."""
    clock: Clock = request.app.state.clock
    result = get_ship_what_if(repo, clock, ideas)
    return ShipWhatIfOut(
        ideas=result.ideas,
        before=ShipClockOut.from_result(result.before),
        after=ShipClockOut.from_result(result.after),
    )
