from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.films import WatchLinkOut
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import StreamingNowResult, get_streaming_now
from homeserver.store.repo import Repository

router = APIRouter()

# Required wherever TMDB-derived data is shown (docs/streaming-radar.md).
ATTRIBUTION = (
    "Streaming data from JustWatch, via TMDB. This product uses TMDB and the TMDB APIs "
    "but is not endorsed, certified, or otherwise approved by TMDB."
)


class StreamingFilmOut(BaseModel):
    title: str
    year: int | None
    link: str
    available_since: date
    services: list[str]
    tmdb_id: int | None = None
    genres: list[str] = []
    watch: list[WatchLinkOut] = []


class StreamingNow(BaseModel):
    films: list[StreamingFilmOut]
    attribution: str
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: StreamingNowResult) -> "StreamingNow":
        return cls(
            films=[
                StreamingFilmOut(**{**vars(f), "watch": [vars(x) for x in f.watch]})
                for f in result.films
            ],
            attribution=ATTRIBUTION,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/streaming/now")
def streaming_now(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> StreamingNow:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return StreamingNow.from_result(get_streaming_now(repo, settings, clock))
