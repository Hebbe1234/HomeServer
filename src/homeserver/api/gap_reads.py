from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.gapreads import GapReadView, get_gap_reads
from homeserver.store.repo import Repository

router = APIRouter(prefix="/gap-reads")


class GapReadOut(BaseModel):
    id: str
    title: str
    url: str | None
    minutes: int
    start: datetime
    end: datetime
    offline_url: str

    @classmethod
    def from_view(cls, v: GapReadView) -> "GapReadOut":
        return cls(
            id=v.id,
            title=v.title,
            url=v.url,
            minutes=v.minutes,
            start=v.start,
            end=v.end,
            offline_url=f"/instapaper/{v.id}/offline",
        )


@router.get("")
def list_gap_reads(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[GapReadOut]:
    """One saved article per short (10-25 min) free gap in the next two weeks."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [GapReadOut.from_view(v) for v in get_gap_reads(repo, settings, clock)]


class FeedbackIn(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    action: Literal["read", "skip"]


@router.post("/feedback", status_code=204)
def post_feedback(
    body: FeedbackIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> None:
    """`read` hides the article for good, `skip` ("not this one") for 30 days."""
    clock: Clock = request.app.state.clock
    repo.record_gap_read_feedback(body.id, body.action, clock.now())
