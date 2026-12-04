from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ArrShelfResult, get_arr_shelf
from homeserver.store.repo import Repository

router = APIRouter()


class ArrItemOut(BaseModel):
    service: str
    title: str
    subtitle: str
    at: datetime | None


class ArrDiskOut(BaseModel):
    path: str
    percent: float
    threshold: float
    days_left: float | None


class ArrShelf(BaseModel):
    arrived: list[ArrItemOut]
    upcoming: list[ArrItemOut]
    downloading: int
    disk: ArrDiskOut | None
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: ArrShelfResult) -> "ArrShelf":
        return cls(
            arrived=[ArrItemOut(**vars(i)) for i in result.arrived],
            upcoming=[ArrItemOut(**vars(i)) for i in result.upcoming],
            downloading=result.downloading,
            disk=ArrDiskOut(**vars(result.disk)) if result.disk else None,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/arr")
def arr_shelf(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ArrShelf:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_arr_shelf(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no arr data yet")
    return ArrShelf.from_result(result)
