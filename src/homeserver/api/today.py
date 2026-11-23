from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import CurrentWeather, get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import DayItem, DayResult, SourceInfo, get_day
from homeserver.store.repo import Repository

router = APIRouter()


class DayItemOut(BaseModel):
    kind: Literal["event", "task"]
    id: str
    title: str
    group: Literal["overdue", "all_day", "timed", "anytime"]
    start: str | None
    end: str | None
    priority: int | None
    state: Literal["ended", "current", "upcoming"] | None

    @classmethod
    def from_item(cls, item: DayItem) -> "DayItemOut":
        return cls(**vars(item))


class SourceInfoOut(BaseModel):
    available: bool
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_info(cls, info: SourceInfo) -> "SourceInfoOut":
        return cls(**vars(info))


class Today(BaseModel):
    date: date
    in_window: bool
    items: list[DayItemOut]
    tomorrow_preview: list[DayItemOut]
    weather: CurrentWeather | None
    sources: dict[str, SourceInfoOut]

    @classmethod
    def from_result(cls, result: DayResult) -> "Today":
        weather = result.weather
        return cls(
            date=result.date,
            in_window=result.in_window,
            items=[DayItemOut.from_item(i) for i in result.items],
            tomorrow_preview=[DayItemOut.from_item(i) for i in result.tomorrow_preview],
            weather=CurrentWeather(**vars(weather)) if weather else None,
            sources={name: SourceInfoOut.from_info(info) for name, info in result.sources.items()},
        )


@router.get("/today")
def get_today(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    day: Annotated[date | None, Query(alias="date")] = None,
) -> Today:
    """One day of events and tasks, merged and ordered, from the stored snapshots."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return Today.from_result(get_day(repo, settings, clock, day))
