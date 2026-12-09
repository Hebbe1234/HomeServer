from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

from homeserver.ark import ark_link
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
    ark_url: str | None = None  # the local article for the film; Ark on only

    @model_serializer(mode="wrap")
    def _drop_absent_ark_url(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("ark_url") is None:
            data.pop("ark_url", None)  # Ark off: the payload is exactly what it was before
        return data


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


MAX_ARK_FILMS = (
    12  # newest films that get a local-article lookup (cached, so cheap after the first)
)


def build_films(repo: Repository, settings: Settings, clock: Clock, days: int) -> Films | None:
    result = get_films(repo, settings, clock, days)
    if result is None:
        return None
    body = Films.from_result(result)
    for film in body.films[:MAX_ARK_FILMS]:
        film.ark_url = ark_link(settings.ark_url, film.title, "en")
    return body


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/films")
def films(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=3650)] = 90,
) -> Films:
    body = build_films(repo, request.app.state.settings, request.app.state.clock, days)
    if body is None:
        raise HTTPException(status_code=404, detail="no film data yet")
    return body
