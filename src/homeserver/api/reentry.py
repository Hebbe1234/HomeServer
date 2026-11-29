from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.away import AwayWindow
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.reentry import (
    BeforeYouGo,
    Entry,
    Kind,
    Reason,
    Reentry,
    ReentryResult,
    State,
    get_reentry,
)
from homeserver.store.repo import Repository

router = APIRouter()


class EntryOut(BaseModel):
    """One line of a card, whatever source it came from."""

    kind: Kind
    title: str
    day: date | None
    reason: Reason | None

    @classmethod
    def from_entry(cls, e: Entry) -> "EntryOut":
        return cls(kind=e.kind, title=e.title, day=e.day, reason=e.reason)


class AwayWindowOut(BaseModel):
    start: datetime
    end: datetime
    source: str
    title: str | None

    @classmethod
    def from_window(cls, w: AwayWindow) -> "AwayWindowOut":
        return cls(start=w.start, end=w.end, source=w.source, title=w.title)


class WeatherNowOut(BaseModel):
    temperature_c: float
    weather_code: int


class BeforeYouGoOut(BaseModel):
    loans: list[EntryOut]
    birthdays: list[EntryOut]
    tasks: list[EntryOut]
    weather: WeatherNowOut | None

    @classmethod
    def from_result(cls, r: BeforeYouGo) -> "BeforeYouGoOut":
        return cls(
            loans=[EntryOut.from_entry(e) for e in r.loans],
            birthdays=[EntryOut.from_entry(e) for e in r.birthdays],
            tasks=[EntryOut.from_entry(e) for e in r.tasks],
            weather=WeatherNowOut(**vars(r.weather)) if r.weather else None,
        )


class ReentryCardOut(BaseModel):
    lines: list[EntryOut]
    hidden_overdue: int
    show_all: list[EntryOut]

    @classmethod
    def from_result(cls, r: Reentry) -> "ReentryCardOut":
        return cls(
            lines=[EntryOut.from_entry(e) for e in r.lines],
            hidden_overdue=r.hidden_overdue,
            show_all=[EntryOut.from_entry(e) for e in r.show_all],
        )


class ReentryOut(BaseModel):
    state: State
    window: AwayWindowOut | None
    day_one: bool
    before: BeforeYouGoOut | None
    back: ReentryCardOut | None

    @classmethod
    def from_result(cls, r: ReentryResult) -> "ReentryOut":
        return cls(
            state=r.state,
            window=AwayWindowOut.from_window(r.window) if r.window else None,
            day_one=r.day_one,
            before=BeforeYouGoOut.from_result(r.before) if r.before else None,
            back=ReentryCardOut.from_result(r.back) if r.back else None,
        )


def build_reentry(repo: Repository, settings: Settings, clock: Clock) -> ReentryOut:
    return ReentryOut.from_result(get_reentry(repo, settings, clock))


@router.get("/reentry")
def reentry(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ReentryOut:
    """Before-you-go card ahead of a trip, re-entry card after one, else just the state."""
    return build_reentry(repo, request.app.state.settings, request.app.state.clock)
