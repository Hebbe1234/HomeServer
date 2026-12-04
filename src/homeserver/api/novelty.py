from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.novelty_view import NoveltyResult, Status, get_novelty
from homeserver.store.repo import Repository

router = APIRouter()


class NoveltyDomainOut(BaseModel):
    domain: str
    index: float
    new: int
    distinct: int


class NoveltyNudgeOut(BaseModel):
    title: str
    venue: str
    start: str
    url: str | None


class NoveltyOut(BaseModel):
    """How new the last 30 days were against the 90 before, per domain (1 is all new)."""

    status: Status
    week_start: date | None = None
    index: float | None = None
    domains: list[NoveltyDomainOut] = []
    stalest: str | None = None
    line: str | None = None
    low_weeks: int = 0
    note: str | None = None
    nudge: NoveltyNudgeOut | None = None

    @classmethod
    def from_result(cls, r: NoveltyResult) -> "NoveltyOut":
        return cls(
            status=r.status,
            week_start=r.week_start,
            index=r.index,
            domains=[NoveltyDomainOut(**vars(d)) for d in r.domains or []],
            stalest=r.stalest,
            line=r.line,
            low_weeks=r.low_weeks,
            note=r.note,
            nudge=NoveltyNudgeOut(**vars(r.nudge)) if r.nudge else None,
        )


def build_novelty_out(repo: Repository, settings: Settings, clock: Clock) -> NoveltyOut:
    return NoveltyOut.from_result(get_novelty(repo, settings, clock))


@router.get("/novelty")
def novelty(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> NoveltyOut:
    """The novelty index, the stalest area, and (after 3 low weeks) a Day note and a nudge."""
    return build_novelty_out(repo, request.app.state.settings, request.app.state.clock)
