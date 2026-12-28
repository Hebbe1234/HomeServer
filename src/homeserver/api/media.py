import logging
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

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
from homeserver.media_delete import delete_titles
from homeserver.sources.jellyfin.client import JellyfinFetchError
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
    marked: bool


class StoredItemOut(BaseModel):
    id: str
    kind: str
    title: str
    year: int | None
    size_bytes: int
    seasons: list[SeasonSizeOut]
    marked: bool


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


def _stored_titles(repo: Repository, settings: Settings, clock: Clock) -> dict[str, dict[str, Any]]:
    result = get_media_storage(repo, settings, clock)
    return {str(i["id"]): i for i in result.items} if result else {}


Season = Annotated[int | None, Query(ge=0, le=10_000)]  # absent: the whole title


@router.put("/media/marks/{item_id}", status_code=204)
def mark(
    item_id: str,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    season: Season = None,
) -> None:
    clock: Clock = request.app.state.clock
    item = _stored_titles(repo, request.app.state.settings, clock).get(item_id)
    if item is None or (
        season is not None and season not in {s["number"] for s in item["seasons"]}
    ):
        raise HTTPException(status_code=404, detail="no such title")
    repo.mark_media(item_id, clock.now(), -1 if season is None else season)
    repo.session.commit()


@router.delete("/media/marks/{item_id}", status_code=204)
def unmark(
    item_id: str, repo: Annotated[Repository, Depends(get_repo)], season: Season = None
) -> None:
    repo.unmark_media(item_id, -1 if season is None else season)
    repo.session.commit()


class MarkRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    season: int | None = Field(default=None, ge=0)


class DeleteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MarkRef] = Field(min_length=1, max_length=200)  # what the person saw and confirmed
    confirm: bool = False


class FailedOut(BaseModel):
    title: str
    reason: str


class DeleteOut(BaseModel):
    deleted: list[MarkRef]
    failed: list[FailedOut]
    freed_bytes: int


def _season(item: dict[str, Any], number: int) -> dict[str, Any] | None:
    return next((s for s in item["seasons"] if s["number"] == number), None)


@router.post("/media/marks/delete")
async def delete_marked(
    body: DeleteIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> DeleteOut:
    """Permanently delete the listed titles and seasons that are still marked. Failures stay
    marked. A listed whole series covers its listed seasons."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    if not body.confirm:
        raise HTTPException(status_code=400, detail="deleting needs confirm=true")
    if not settings.jellyfin_url or settings.jellyfin_api_key is None:
        raise HTTPException(status_code=503, detail="jellyfin is not configured")
    titles = _stored_titles(repo, settings, clock)
    chosen: dict[tuple[str, int], None] = {}
    for ref in body.items:
        item = titles.get(ref.id)
        if item is None:
            continue
        if ref.season is None:
            if item["marked"]:
                chosen[(ref.id, -1)] = None
        elif (season := _season(item, ref.season)) and season["marked"]:
            chosen[(ref.id, ref.season)] = None
    picked = [(i, n) for i, n in chosen if n == -1 or (i, -1) not in chosen]
    out = DeleteOut(deleted=[], failed=[], freed_bytes=0)
    if not picked:
        return out
    try:
        outcomes = await delete_titles(
            settings, [(i, str(titles[i]["kind"]), n) for i, n in picked]
        )
    except JellyfinFetchError:
        raise HTTPException(status_code=502, detail="jellyfin could not be read") from None
    now = clock.now()
    for o in outcomes:
        item = titles[o.item_id]
        title, key, size = str(item["title"]), o.arr_key, int(item["size_bytes"])
        if o.season != -1:
            title = f"{title}, season {o.season}" if o.season else f"{title}, specials"
            # its own key, so the shelf trim log counts the space without hiding the series
            key = f"{key}:s{o.season}" if key else None
            season = _season(item, o.season)
            size = int(season["size_bytes"]) if season else 0
        if key is None:
            out.failed.append(FailedOut(title=title, reason=o.error or "not deleted"))
            continue
        repo.set_media_removed(o.item_id, now, o.season)
        repo.add_shelf_decision(key, title, "remove", now, freed_bytes=size)
        out.deleted.append(MarkRef(id=o.item_id, season=None if o.season == -1 else o.season))
        out.freed_bytes += size
    repo.session.commit()
    return out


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
