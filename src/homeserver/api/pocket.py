from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pocket import PocketKind
from homeserver.pocket_today import PocketResult, get_pocket
from homeserver.store.repo import Repository

router = APIRouter()


class PocketItemOut(BaseModel):
    kind: PocketKind
    text: str
    reason: str


class PocketOut(BaseModel):
    """What to take along. `leave_by` is the typical departure today, `show_from` 45 minutes
    before it; `return_time` is the guessed time you are back (its source is `calendar`,
    `presence` or `fallback`)."""

    items: list[PocketItemOut]
    leave_by: datetime
    show_from: datetime
    return_time: datetime
    leave_by_source: str
    return_time_source: str

    @classmethod
    def from_result(cls, r: PocketResult) -> "PocketOut":
        return cls(
            items=[PocketItemOut(kind=i.kind, text=i.text, reason=i.reason) for i in r.items],
            leave_by=r.leave_by,
            show_from=r.show_from,
            return_time=r.return_time,
            leave_by_source=r.leave_by_source,
            return_time_source=r.return_time_source,
        )


def build_pocket(repo: Repository, settings: Settings, clock: Clock) -> PocketOut:
    return PocketOut.from_result(get_pocket(repo, settings, clock))


@router.get("/pocket")
def pocket(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> PocketOut:
    """What to take with you when you leave: books due, weather gear for the return time, gifts,
    errands and the always-carry list. Sources without data contribute nothing."""
    return build_pocket(repo, request.app.state.settings, request.app.state.clock)
