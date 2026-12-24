from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.folketing import WatchedBill, watched_bills
from homeserver.store.repo import Repository

router = APIRouter()


class StageStepOut(BaseModel):
    status: str
    next_vote: date | None
    changed_at: datetime


class BillOut(BaseModel):
    id: int
    number: str
    title: str
    status: str
    next_vote: date | None
    matched_topics: list[str]
    changed_at: datetime
    history: list[StageStepOut]


class FolketingOut(BaseModel):
    """Danish Parliament bills touching the owner's topics. Source: Folketinget (oda.ft.dk)."""

    bills: list[BillOut]
    as_of: datetime | None = None  # the last successful poll; null before the first one


def _bill(b: WatchedBill) -> BillOut:
    return BillOut(
        id=b.id,
        number=b.number,
        title=b.title,
        status=b.status,
        next_vote=b.next_vote,
        matched_topics=b.matched_topics,
        changed_at=b.changed_at,
        history=[StageStepOut(**vars(s)) for s in b.history],
    )


def build_folketing(repo: Repository) -> FolketingOut:
    status = repo.get_status("folketing")
    return FolketingOut(
        bills=[_bill(b) for b in watched_bills(repo)],
        as_of=status.last_success if status else None,
    )


@router.get("/folketing")
def folketing(repo: Annotated[Repository, Depends(get_repo)]) -> FolketingOut:
    """Watched bills, newest change first; an empty list until the first poll found a match."""
    return build_folketing(repo)
