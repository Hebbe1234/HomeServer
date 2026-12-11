import datetime as dt
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.almanac import Entry, load_almanac, next_occurrence, visible_entries
from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Repository

router = APIRouter(prefix="/almanac")

MAX_DAYS = 400


class AlmanacItem(BaseModel):
    id: str
    title: str
    url: str
    date: dt.date
    days_until: int
    approx: bool
    verified_on: dt.date


class AlmanacOut(BaseModel):
    days: int
    items: list[AlmanacItem]


class SnoozeIn(BaseModel):
    until: date


class AnswerOut(BaseModel):
    id: str
    year: int
    dismissed: bool
    snoozed_until: date | None


def get_entries() -> list[Entry]:
    return load_almanac()


def build_almanac(repo: Repository, entries: list[Entry], clock: Clock, days: int) -> AlmanacOut:
    today = clock.now().date()
    due = visible_entries(entries, today, days, repo.list_almanac_dismissals())
    return AlmanacOut(
        days=days,
        items=[
            AlmanacItem(
                id=e.id,
                title=e.title,
                url=e.url,
                date=d,
                days_until=(d - today).days,
                approx=e.approx,
                verified_on=e.verified_on,
            )
            for e, d in due
        ],
    )


def _upcoming_year(entries: list[Entry], key: str, today: date) -> int:
    for entry in entries:
        if entry.id == key:
            return next_occurrence(entry, today).year
    raise HTTPException(status_code=404, detail="unknown almanac entry")


@router.get("", response_model=AlmanacOut)
def get_almanac(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    entries: Annotated[list[Entry], Depends(get_entries)],
    days: Annotated[int, Query(ge=1, le=MAX_DAYS, description="look-ahead in days")] = 60,
) -> AlmanacOut:
    """Admin dates (tax deadlines and the like) due within `days`, soonest first, leaving out
    what was dismissed for its year or is snoozed."""
    return build_almanac(repo, entries, request.app.state.clock, days)


@router.post("/{key}/dismiss", response_model=AnswerOut)
def dismiss(
    key: str,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    entries: Annotated[list[Entry], Depends(get_entries)],
) -> AnswerOut:
    """Hide the entry's coming date for its year; it returns with next year's date."""
    year = _upcoming_year(entries, key, request.app.state.clock.now().date())
    row = repo.set_almanac_dismissal(key, year, dismissed=True, snoozed_until=None)
    repo.session.commit()
    return AnswerOut(id=key, year=year, dismissed=row.dismissed, snoozed_until=None)


@router.post("/{key}/snooze", response_model=AnswerOut)
def snooze(
    key: str,
    body: SnoozeIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    entries: Annotated[list[Entry], Depends(get_entries)],
) -> AnswerOut:
    """Hide the entry's coming date until `until` (a later day than today)."""
    today = request.app.state.clock.now().date()
    year = _upcoming_year(entries, key, today)
    if body.until <= today:
        raise HTTPException(status_code=422, detail="until must be after today")
    row = repo.set_almanac_dismissal(key, year, dismissed=False, snoozed_until=body.until)
    repo.session.commit()
    return AnswerOut(id=key, year=year, dismissed=False, snoozed_until=row.snoozed_until)
