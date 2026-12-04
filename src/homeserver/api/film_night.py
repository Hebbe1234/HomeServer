from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import FilmNightResult, get_film_night
from homeserver.store.repo import Repository

router = APIRouter()


class FilmNightItemOut(BaseModel):
    title: str
    year: int | None
    source: Literal["cinema", "shelf"]
    seen: bool
    on_shelf: bool
    venue: str | None
    start: datetime | None
    url: str | None


class FilmNight(BaseModel):
    cinema_on_watchlist: list[FilmNightItemOut]
    shelf_on_watchlist: list[FilmNightItemOut]
    shelf_other: list[FilmNightItemOut]
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: FilmNightResult) -> "FilmNight":
        return cls(
            cinema_on_watchlist=[FilmNightItemOut(**vars(f)) for f in result.cinema_on_watchlist],
            shelf_on_watchlist=[FilmNightItemOut(**vars(f)) for f in result.shelf_on_watchlist],
            shelf_other=[FilmNightItemOut(**vars(f)) for f in result.shelf_other],
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/film-night")
def film_night(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> FilmNight:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_film_night(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no film night data yet")
    return FilmNight.from_result(result)
