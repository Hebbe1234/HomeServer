from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ActivitiesResult, get_activities
from homeserver.store.repo import Repository

router = APIRouter()


class ActivityOut(BaseModel):
    id: int
    name: str
    type: str
    started_at: datetime
    distance_m: int
    duration_s: int
    calories: int | None
    avg_hr: int | None


class Activities(BaseModel):
    activities: list[ActivityOut]
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: ActivitiesResult) -> "Activities":
        return cls(
            activities=[ActivityOut(**vars(a)) for a in result.activities],
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/activities")
def activities(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=3650)] = 30,
    type: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> Activities:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return Activities.from_result(get_activities(repo, settings, clock, days, type, limit))
