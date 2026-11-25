from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import SleepResult, get_sleep
from homeserver.store.repo import Repository

router = APIRouter()


class SleepDayOut(BaseModel):
    day: str
    sleep_hours: float | None


class SleepOut(BaseModel):
    days: list[SleepDayOut]
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: SleepResult) -> "SleepOut":
        return cls(
            days=[SleepDayOut(**vars(d)) for d in result.days],
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/garmin/sleep")
def sleep(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> SleepOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return SleepOut.from_result(get_sleep(repo, settings, clock, days))
