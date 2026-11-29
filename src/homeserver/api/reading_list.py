from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ReadingListResult, get_reading_list
from homeserver.store.repo import Repository

router = APIRouter()


class ReadingItemOut(BaseModel):
    id: str
    title: str
    url: str | None
    domain: str | None
    saved_at: datetime
    progress: float
    liked: bool
    archived: bool
    offline: bool
    tags: list[str]
    folder: str


class ReadingFolderOut(BaseModel):
    slug: str
    title: str
    count: int
    unread: int


class OfflineOut(BaseModel):
    saved: int
    total: int
    rescued: int


class ReadingList(BaseModel):
    folders: list[ReadingFolderOut]
    items: list[ReadingItemOut]
    unread_total: int
    oldest_unread: datetime | None
    as_of: datetime | None
    stale: bool
    copies: OfflineOut
    rescued: list[ReadingItemOut]

    @classmethod
    def from_result(cls, result: ReadingListResult) -> "ReadingList":
        return cls(
            folders=[ReadingFolderOut(**vars(f)) for f in result.folders],
            items=[ReadingItemOut(**vars(i)) for i in result.items],
            unread_total=result.unread_total,
            oldest_unread=result.oldest_unread,
            as_of=result.as_of,
            stale=result.stale,
            copies=OfflineOut(**vars(result.offline)),
            rescued=[ReadingItemOut(**vars(i)) for i in result.rescued],
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/reading-list")
def reading_list(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    folder: str | None = None,
    unread: bool = False,
) -> ReadingList:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return ReadingList.from_result(get_reading_list(repo, settings, clock, folder, unread))


# Saved pages are other people's markup: never let one run script or reach the hub's origin.
# `sandbox` without `allow-scripts` gives the page an opaque origin and no script execution.
OFFLINE_HTML_CSP = (
    "sandbox; default-src 'none'; img-src https: data:; style-src 'unsafe-inline'; "
    "font-src https: data:"
)


@router.get("/instapaper/{bookmark_id}/offline")
def offline_copy(
    bookmark_id: int,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    format: str = "text",
) -> Response:
    """The saved copy of a bookmark: plain text by default, `format=html` for the saved page."""
    if format not in ("text", "html"):
        raise HTTPException(status_code=422, detail="format must be text or html")
    if bookmark_id not in repo.list_archive_copies():
        raise HTTPException(status_code=404, detail="no offline copy")
    settings: Settings = request.app.state.settings
    # The file name comes from the integer id only, never from the stored path.
    suffix = "txt" if format == "text" else "html"
    file = Path(settings.archive_dir) / f"{bookmark_id}.{suffix}"
    if not file.is_file():
        raise HTTPException(status_code=404, detail="no offline copy")
    if format == "text":
        return FileResponse(file, media_type="text/plain; charset=utf-8")
    return FileResponse(
        file,
        media_type="text/html",
        headers={"Content-Security-Policy": OFFLINE_HTML_CSP},
    )
