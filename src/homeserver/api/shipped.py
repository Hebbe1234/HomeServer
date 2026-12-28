from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.shipped_job import (
    ShippedWeek,
    dismiss_shipped,
    is_dismissed,
    load_history,
    load_shipped,
)
from homeserver.store.repo import Repository

router = APIRouter()

WEEK_PATTERN = r"^\d{4}-W\d{2}$"


class ShippedItemOut(BaseModel):
    area: str
    sentence: str
    link: str | None


class ShippedOut(BaseModel):
    week: str | None
    items: list[ShippedItemOut]
    generated_at: datetime | None
    dismissed: bool = False

    @classmethod
    def from_result(cls, result: ShippedWeek, dismissed: bool = False) -> "ShippedOut":
        return cls(
            week=result.week,
            items=[ShippedItemOut(**vars(i)) for i in result.items],
            generated_at=result.generated_at,
            dismissed=dismissed,
        )


@router.get("/shipped")
def shipped(
    repo: Annotated[Repository, Depends(get_repo)],
    week: Annotated[str | None, Query(pattern=WEEK_PATTERN)] = None,
) -> ShippedOut:
    """What shipped in the latest stored week (or `?week=2026-W49`); empty before the first run."""
    result = load_shipped(repo, week)
    dismissed = result.week is not None and is_dismissed(repo, result.week)
    return ShippedOut.from_result(result, dismissed)


class HistoryOut(BaseModel):
    weeks: list[ShippedOut]


@router.get("/shipped/history")
def history(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> HistoryOut:
    """Every finished week of the shipped log, newest first."""
    clock: Clock = request.app.state.clock
    weeks = load_history(repo, clock.now(), request.app.state.settings.timezone)
    return HistoryOut(weeks=[ShippedOut.from_result(w) for w in weeks])


@router.post("/shipped/dismiss", status_code=204)
def dismiss(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    """Hide the 'New this week' card for the latest stored week; the next week's log shows again."""
    result = load_shipped(repo, None)
    if result.week is None:
        raise HTTPException(status_code=404, detail="no shipped log to dismiss yet")
    clock: Clock = request.app.state.clock
    dismiss_shipped(repo, result.week, clock.now())
    repo.session.commit()
    return Response(status_code=204)
