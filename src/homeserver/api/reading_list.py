from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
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
    tags: list[str]
    folder: str


class ReadingFolderOut(BaseModel):
    slug: str
    title: str
    count: int
    unread: int


class ReadingList(BaseModel):
    folders: list[ReadingFolderOut]
    items: list[ReadingItemOut]
    unread_total: int
    oldest_unread: datetime | None
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: ReadingListResult) -> "ReadingList":
        return cls(
            folders=[ReadingFolderOut(**vars(f)) for f in result.folders],
            items=[ReadingItemOut(**vars(i)) for i in result.items],
            unread_total=result.unread_total,
            oldest_unread=result.oldest_unread,
            as_of=result.as_of,
            stale=result.stale,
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
