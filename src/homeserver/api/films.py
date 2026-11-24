from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import FilmsResult, get_films
from homeserver.store.repo import Repository

router = APIRouter()


class FilmOut(BaseModel):
    title: str
    year: int | None
    rating: float | None
    rewatch: bool
    watched: date
    link: str


class MonthCount(BaseModel):
    month: int
    count: int


class Films(BaseModel):
    films: list[FilmOut]
    monthly_counts: list[MonthCount]
    year: int
    average_rating: float | None
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: FilmsResult) -> "Films":
        return cls(
            films=[FilmOut(**vars(f)) for f in result.films],
            monthly_counts=[MonthCount(**vars(m)) for m in result.monthly_counts],
            year=result.year,
            average_rating=result.average_rating,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/films")
def films(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=3650)] = 90,
) -> Films:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_films(repo, settings, clock, days)
    if result is None:
        raise HTTPException(status_code=404, detail="no film data yet")
    return Films.from_result(result)
