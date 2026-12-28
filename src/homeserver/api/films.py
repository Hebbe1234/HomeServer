import asyncio
import logging
import re
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import FilmsResult, get_films
from homeserver.rainy_stockpile_state import radarr_service
from homeserver.sources.arr.client import (
    ArrFetchError,
    lookup_movie,
    lookup_title,
    request_movie,
    usual_profile,
)
from homeserver.sources.streaming.client import (
    TmdbFetchError,
    fetch_details,
    fetch_poster_path,
)
from homeserver.store.repo import Repository

router = APIRouter()
log = logging.getLogger(__name__)

IMAGE_BASE = "https://image.tmdb.org/t/p/w342"
POSTER_TIMEOUT_SECONDS = 15.0
# Ratings move; TMDB allows keeping its data for at most six months.
DETAILS_MAX_AGE_SECONDS = 30 * 86400
_POSTER_PATH = re.compile(r"/[A-Za-z0-9_-]+\.(?:jpg|png)")


class FilmOut(BaseModel):
    title: str
    year: int | None
    rating: float | None
    rewatch: bool
    watched: date
    link: str
    tmdb_id: int | None = None


class MonthCount(BaseModel):
    month: int
    count: int


class WatchLinkOut(BaseModel):
    service: str
    url: str
    direct: bool


class WatchlistOut(BaseModel):
    title: str
    year: int | None
    link: str
    services: list[str]
    other_services: list[str]
    checked: bool
    on_shelf: bool
    in_radarr: bool
    tmdb_id: int | None = None
    genres: list[str] = []
    watch: list[WatchLinkOut] = []


class AddRequest(BaseModel):
    link: str  # the watchlist film's Letterboxd URI


class Films(BaseModel):
    films: list[FilmOut]
    monthly_counts: list[MonthCount]
    year: int
    average_rating: float | None
    as_of: datetime
    stale: bool
    watchlist: list[WatchlistOut] = []
    can_add: bool = False  # Radarr is configured

    @classmethod
    def from_result(cls, result: FilmsResult) -> "Films":
        return cls(
            films=[FilmOut(**vars(f)) for f in result.films],
            monthly_counts=[MonthCount(**vars(m)) for m in result.monthly_counts],
            year=result.year,
            average_rating=result.average_rating,
            as_of=result.as_of,
            stale=result.stale,
            watchlist=[
                WatchlistOut(**{**vars(w), "watch": [vars(x) for x in w.watch]})
                for w in result.watchlist
            ],
        )


def build_films(repo: Repository, settings: Settings, clock: Clock, days: int) -> Films | None:
    result = get_films(repo, settings, clock, days)
    if result is None:
        return None
    body = Films.from_result(result)
    body.can_add = radarr_service(settings) is not None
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


def _known_film(repo: Repository, tmdb_id: int) -> bool:
    return any(
        r.payload.get("tmdb_id") == tmdb_id
        for source, kind in (("streaming", "film_streaming"), ("letterboxd", "film_watch"))
        for r in repo.list_records(source, kind)
    )


@router.get("/films/poster/{tmdb_id}")
def film_poster(
    tmdb_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """The TMDB poster of a film the hub has stored, fetched once and kept on disk."""
    return poster_response(
        request, tmdb_id, f"tmdb-{tmdb_id}.img", lambda: _known_film(repo, tmdb_id)
    )


def poster_response(
    request: Request,
    tmdb_id: int,
    filename: str,
    known: Callable[[], bool],
    *,
    series: bool = False,
) -> Response:
    """One TMDB poster from the disk cache, fetched when `known` says the hub has the title."""
    settings: Settings = request.app.state.settings
    headers = {"Cache-Control": "max-age=86400"}
    missing = HTTPException(status_code=404, detail="no such poster")
    path = Path(settings.media_poster_dir) / filename
    try:
        return Response(path.read_bytes(), media_type="image/jpeg", headers=headers)
    except OSError:
        pass
    if settings.tmdb_api_key is None or not known():
        raise missing
    try:
        data = asyncio.run(
            _download_poster(settings.tmdb_api_key.get_secret_value(), tmdb_id, series)
        )
    except (TmdbFetchError, httpx.HTTPError) as exc:
        log.warning("tmdb poster fetch failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="poster unavailable") from None
    if data is None:
        raise missing
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError as exc:
        log.warning("poster cache write failed: %s", type(exc).__name__)
    return Response(data, media_type="image/jpeg", headers=headers)


class DetailsOut(BaseModel):
    overview: str | None
    runtime_min: int | None
    rating: float | None
    directors: list[str]
    cast: list[str]
    genres: list[str]
    seasons: int | None


def known_series(repo: Repository, tmdb_id: int) -> bool:
    """A series on the Simkl lists (Simkl sends the TMDB id as text)."""
    return any(
        str(r.payload.get("tmdb_id")) == str(tmdb_id) for r in repo.list_records("simkl", "series")
    )


def _known_title(repo: Repository, tmdb_id: int, kind: str) -> bool:
    """A library title of that kind, or (films only) a film on the lists."""
    if kind == "movie" and _known_film(repo, tmdb_id):
        return True
    if kind == "series" and known_series(repo, tmdb_id):
        return True
    return any(
        r.payload.get("tmdb_id") == tmdb_id and r.payload.get("kind") == kind
        for r in repo.list_records("jellyfin", "media")
    )


@router.get("/films/details/{tmdb_id}")
def title_details(
    tmdb_id: int,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    kind: Literal["movie", "series"] = "movie",
) -> DetailsOut:
    """Rating, length, people and description of a title the hub has stored, kept on disk."""
    settings: Settings = request.app.state.settings
    path = Path(settings.media_poster_dir) / f"tmdb-{kind}-{tmdb_id}.json"
    try:
        if time.time() - path.stat().st_mtime < DETAILS_MAX_AGE_SECONDS:
            return DetailsOut.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        pass
    if settings.tmdb_api_key is None or not _known_title(repo, tmdb_id, kind):
        raise HTTPException(status_code=404, detail="no such details")
    try:
        key = settings.tmdb_api_key.get_secret_value()
        body = asyncio.run(_download_details(key, tmdb_id, kind))
    except TmdbFetchError as exc:
        log.warning("tmdb details fetch failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="details unavailable") from None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body.model_dump_json(), encoding="utf-8")
    except OSError as exc:
        log.warning("details cache write failed: %s", type(exc).__name__)
    return body


async def _download_details(api_key: str, tmdb_id: int, kind: str) -> DetailsOut:
    async with httpx.AsyncClient(timeout=POSTER_TIMEOUT_SECONDS) as client:
        found = await fetch_details(client, api_key, tmdb_id, series=kind == "series")
    return DetailsOut(**vars(found))


async def _download_poster(api_key: str, tmdb_id: int, series: bool = False) -> bytes | None:
    async with httpx.AsyncClient(timeout=POSTER_TIMEOUT_SECONDS) as client:
        poster = await fetch_poster_path(client, api_key, tmdb_id, series=series)
        if poster is None or not _POSTER_PATH.fullmatch(poster):
            return None
        response = await client.get(f"{IMAGE_BASE}{poster}")
        response.raise_for_status()
        return response.content


@router.post("/films/watchlist/add")
async def add_to_radarr(
    request: Request, wanted: AddRequest, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, str]:
    """Add one watchlist film to Radarr and search for it. Safe to repeat."""
    settings: Settings = request.app.state.settings
    service = radarr_service(settings)
    if service is None:
        raise HTTPException(status_code=503, detail="radarr is not configured")
    film = next(
        (
            r.payload
            for r in repo.list_records("letterboxd", "film_watchlist")
            if wanted.link and r.payload.get("link") == wanted.link
        ),
        None,
    )
    if film is None:
        raise HTTPException(status_code=404, detail="that film is not on the watchlist")
    tmdb_id = next(
        (
            r.payload.get("tmdb_id")
            for r in repo.list_records("streaming", "film_streaming")
            if r.external_id == wanted.link
        ),
        None,
    )
    try:
        async with httpx.AsyncClient() as client:
            if isinstance(tmdb_id, int):
                found = await lookup_movie(client, service, tmdb_id)
            else:
                found = await lookup_title(client, service, film["title"], film.get("year"))
                # Never guess: a title search must agree on the year.
                if found is not None and found.get("year") != film.get("year"):
                    found = None
            if found is None or not isinstance(found.get("tmdbId"), int):
                raise HTTPException(status_code=422, detail="radarr cannot tell which film this is")
            if found.get("id"):
                return {"status": "already"}
            profile_id = settings.rainy_stockpile_quality_profile_id
            if profile_id is None:
                profile_id = await usual_profile(client, service)
            await request_movie(client, service, settings, found["tmdbId"], profile_id=profile_id)
    except ArrFetchError:
        raise HTTPException(status_code=502, detail="radarr could not add the film") from None
    return {"status": "added"}
