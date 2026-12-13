from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from homeserver.contrarian_job import current_pick
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.models import ContrarianPickRow
from homeserver.store.repo import Repository

router = APIRouter()


class ContrarianPickOut(BaseModel):
    id: int
    month: str
    tmdb_id: int
    title: str
    year: int | None
    poster_path: str | None
    reason: str
    available_on: str
    verdict: str | None
    verdict_at: datetime | None

    @classmethod
    def from_row(cls, row: ContrarianPickRow) -> "ContrarianPickOut":
        return cls(
            id=row.id,
            month=row.month,
            tmdb_id=row.tmdb_id or 0,
            title=row.title or "",
            year=row.year,
            poster_path=row.poster_path,
            reason=row.reason or "",
            available_on=row.available_on,
            verdict=row.verdict,
            verdict_at=row.verdict_at,
        )


class VerdictIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["loved", "fine", "not_for_me"]


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/contrarian")
def contrarian(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> ContrarianPickOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    row = current_pick(repo, settings, clock)
    if row is None:
        raise HTTPException(status_code=404, detail="no contrarian pick this month")
    return ContrarianPickOut.from_row(row)


@router.post("/contrarian/{pick_id}/verdict")
def verdict(
    pick_id: int,
    body: VerdictIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> ContrarianPickOut:
    clock: Clock = request.app.state.clock
    row = repo.contrarian_by_id(pick_id)
    if row is None or row.tmdb_id is None:
        raise HTTPException(status_code=404, detail="no such contrarian pick")
    row.verdict = body.verdict
    row.verdict_at = clock.now()
    repo.session.commit()
    return ContrarianPickOut.from_row(row)
