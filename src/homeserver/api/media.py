import logging
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.media import (
    MediaItem,
    MediaShelvesResult,
    MediaStorageResult,
    get_media_shelves,
    get_media_storage,
    list_media,
)
from homeserver.store.repo import Repository

router = APIRouter()
log = logging.getLogger(__name__)

_ID = re.compile(r"[0-9a-f]{32}")
POSTER_TIMEOUT_SECONDS = 15.0


class MediaItemOut(BaseModel):
    id: str
    kind: str
    title: str
    year: int | None
    genres: list[str]
    overview: str | None
    runtime_min: int | None
    rating: float | None
    official_rating: str | None
    has_poster: bool
    added: datetime | None


class GenreShelfOut(BaseModel):
    genre: str
    items: list[MediaItemOut]


class MediaShelves(BaseModel):
    hero: MediaItemOut | None
    recent: list[MediaItemOut]
    genres: list[GenreShelfOut]
    items: list[MediaItemOut]
    total: int
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: MediaShelvesResult) -> "MediaShelves":
        def out(i: MediaItem) -> MediaItemOut:
            return MediaItemOut(**vars(i))

        return cls(
            hero=out(result.hero) if result.hero else None,
            recent=[out(i) for i in result.recent],
            genres=[
                GenreShelfOut(genre=g.genre, items=[out(i) for i in g.items]) for g in result.genres
            ],
            items=[out(i) for i in result.items],
            total=result.total,
            as_of=result.as_of,
            stale=result.stale,
        )


class SeasonSizeOut(BaseModel):
    number: int | None
    size_bytes: int
    episodes: int


class StoredItemOut(BaseModel):
    id: str
    kind: str
    title: str
    year: int | None
    size_bytes: int
    seasons: list[SeasonSizeOut]


class DiskOut(BaseModel):
    total_bytes: int
    used_bytes: int
    free_bytes: int


class MediaStorage(BaseModel):
    items: list[StoredItemOut]
    movies_bytes: int
    series_bytes: int
    disk: DiskOut | None
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: MediaStorageResult) -> "MediaStorage":
        return cls(
            items=[StoredItemOut(**i) for i in result.items],
            movies_bytes=result.movies_bytes,
            series_bytes=result.series_bytes,
            disk=DiskOut(**vars(result.disk)) if result.disk else None,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/media")
def media_shelves(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> MediaShelves:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_media_shelves(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no media data yet")
    return MediaShelves.from_result(result)


@router.get("/media/storage")
def media_storage(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> MediaStorage:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_media_storage(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no storage data yet")
    return MediaStorage.from_result(result)


def _cached(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


@router.get("/media/{item_id}/poster")
def media_poster(
    item_id: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    settings: Settings = request.app.state.settings
    headers = {"Cache-Control": "max-age=86400"}
    if not _ID.fullmatch(item_id):
        raise HTTPException(status_code=404, detail="no such poster")
    item = next((i for i in list_media(repo) if i.id == item_id), None)
    if item is None or not item.has_poster:
        raise HTTPException(status_code=404, detail="no such poster")
    path = Path(settings.media_poster_dir) / f"{item_id}.img"
    data = _cached(path)
    if data is None:
        if not settings.jellyfin_url or settings.jellyfin_api_key is None:
            raise HTTPException(status_code=404, detail="no such poster")
        url = f"{settings.jellyfin_url.rstrip('/')}/Items/{item_id}/Images/Primary"
        try:
            r = httpx.get(
                url,
                params={"maxWidth": "400"},
                headers={"X-Emby-Token": settings.jellyfin_api_key.get_secret_value()},
                timeout=POSTER_TIMEOUT_SECONDS,
            )
            r.raise_for_status()
        except httpx.HTTPError as exc:
            log.warning("jellyfin poster fetch failed: %s", type(exc).__name__)
            raise HTTPException(status_code=502, detail="poster unavailable") from None
        data = r.content
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError as exc:
            log.warning("poster cache write failed: %s", type(exc).__name__)
        media_type = r.headers.get("content-type", "image/jpeg")
        return Response(data, media_type=media_type, headers=headers)
    return Response(data, media_type="image/jpeg", headers=headers)
