from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import DevActivityResult, get_dev_activity
from homeserver.store.repo import Repository

router = APIRouter()


class DevActivityDayOut(BaseModel):
    day: date
    backlog: int
    ideas: int
    merged_24h: int
    merged_total: int | None


class DevActivity(BaseModel):
    backlog: int | None
    ideas: int | None
    merged_24h: int | None
    merged_total: int | None
    as_of: datetime | None
    stale: bool
    history: list[DevActivityDayOut]

    @classmethod
    def from_result(cls, result: DevActivityResult) -> "DevActivity":
        return cls(
            backlog=result.backlog,
            ideas=result.ideas,
            merged_24h=result.merged_24h,
            merged_total=result.merged_total,
            as_of=result.as_of,
            stale=result.stale,
            history=[DevActivityDayOut(**vars(d)) for d in result.history],
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/dev-activity")
def dev_activity(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=3650)] = 30,
) -> DevActivity:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return DevActivity.from_result(get_dev_activity(repo, settings, clock, days))
