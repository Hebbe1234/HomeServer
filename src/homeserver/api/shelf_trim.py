from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ShelfTrimResult, get_shelf_trim
from homeserver.store.repo import Repository

router = APIRouter()


class TrimCandidateOut(BaseModel):
    key: str
    title: str
    service: str
    size_gb: float
    score: int
    reason: str


class ShelfTrimOut(BaseModel):
    candidates: list[TrimCandidateOut]
    freed_gb: float
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: ShelfTrimResult) -> "ShelfTrimOut":
        return cls(
            candidates=[
                TrimCandidateOut(
                    key=c.key,
                    title=c.title,
                    service=c.service,
                    size_gb=round(c.size_bytes / 1024**3, 1),
                    score=c.score,
                    reason=c.reason,
                )
                for c in result.trim.candidates
            ],
            freed_gb=result.trim.freed_gb,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/shelf-trim")
def shelf_trim(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ShelfTrimOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_shelf_trim(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no arr inventory yet")
    return ShelfTrimOut.from_result(result)
