import datetime as dt
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StrictInt, field_validator

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import CheckinEntry, CheckinsResult, get_checkins, save_checkin
from homeserver.store.repo import Repository

router = APIRouter()


class CheckinIn(BaseModel):
    mood: StrictInt = Field(ge=1, le=5)
    energy: StrictInt = Field(ge=1, le=5)
    note: str | None = Field(default=None, max_length=1000)
    date: dt.date | None = None

    @field_validator("note")
    @classmethod
    def _trim_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 200:
            raise ValueError("note must be at most 200 characters")
        return value or None


class CheckinOut(BaseModel):
    date: dt.date
    mood: int
    energy: int
    note: str | None

    @classmethod
    def from_entry(cls, e: CheckinEntry) -> "CheckinOut":
        return cls(date=e.day, mood=e.mood, energy=e.energy, note=e.note)


class Checkins(BaseModel):
    entries: list[CheckinOut]
    today: CheckinOut | None

    @classmethod
    def from_result(cls, result: CheckinsResult) -> "Checkins":
        return cls(
            entries=[CheckinOut.from_entry(e) for e in result.entries],
            today=CheckinOut.from_entry(result.today) if result.today else None,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.post("/checkin", status_code=201)
def post_checkin(
    body: CheckinIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> CheckinOut:
    """Store today's (or a backfilled day's) check-in; answering again the same day overwrites."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        entry = save_checkin(
            repo, clock.now(), settings.timezone, body.date, body.mood, body.energy, body.note
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return CheckinOut.from_entry(entry)


@router.get("/checkins")
def list_checkins(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> Checkins:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_checkins(repo, settings, clock, days)
    return Checkins.from_result(result)
