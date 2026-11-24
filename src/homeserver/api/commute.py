from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import CommuteResult, get_commute
from homeserver.store.repo import Repository

router = APIRouter()


class Sample(BaseModel):
    observed_at: datetime
    travel_seconds: int
    delay_seconds: int


class TypicalBucket(BaseModel):
    weekday: int  # 0 = Monday, home zone
    hour: int
    median_travel_seconds: float
    samples: int


class DirectionOut(BaseModel):
    direction: str  # home_to_work or work_to_home
    latest: Sample
    typical: list[TypicalBucket]
    worst: Sample


class Commute(BaseModel):
    directions: list[DirectionOut]
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: CommuteResult) -> "Commute":
        return cls(
            directions=[
                DirectionOut(
                    direction=d.direction,
                    latest=Sample(**vars(d.latest)),
                    typical=[TypicalBucket(**vars(b)) for b in d.typical],
                    worst=Sample(**vars(d.worst)),
                )
                for d in result.directions
            ],
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/commute")
def commute(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> Commute:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_commute(repo, settings, clock, days)
    if result is None:
        raise HTTPException(status_code=404, detail="no commute data yet")
    return Commute.from_result(result)
