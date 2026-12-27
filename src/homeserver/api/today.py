from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.guest_mode import GuestOut
from homeserver.api.homework import answered_ids
from homeserver.api.pencilled import PencilledOut
from homeserver.api.tasks import postponement_map
from homeserver.api.weather import CurrentWeather, get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.guest_mode import current_status
from homeserver.pencilled import get_pencilled
from homeserver.pruning_admin import muted_sources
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
    hub: bool = False
    postponements: int = 0  # tasks only: times the due day moved later
    homework_ready: bool = False  # tasks only: the homework desk left a `lektie` comment

    @classmethod
    def from_item(cls, item: DayItem) -> "DayItemOut":
        return cls(**vars(item))


class SourceInfoOut(BaseModel):
    available: bool
    as_of: datetime | None
    stale: bool
    muted: bool = False  # the owner muted it in the pruning review; the screen shows no note

    @classmethod
    def from_info(cls, info: SourceInfo) -> "SourceInfoOut":
        return cls(**vars(info))


class FiredTripwireOut(BaseModel):
    id: int
    text: str
    fired_at: datetime
    fired_value: float | None


class Today(BaseModel):
    date: date
    in_window: bool
    items: list[DayItemOut]
    tomorrow_preview: list[DayItemOut]
    weather: CurrentWeather | None
    sources: dict[str, SourceInfoOut]
    tripwires: list[FiredTripwireOut] = []  # fired, not yet shown; today only
    pencilled: list[PencilledOut] = []  # suggested blocks starting that day (read-only)
    guest: GuestOut = GuestOut(active=False, reason=None, until=None)  # guest mode right now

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
    result = get_day(repo, settings, clock, day)
    out = Today.from_result(result)
    moves = postponement_map(repo, settings, clock)
    homework = answered_ids(repo)
    for item in [*out.items, *out.tomorrow_preview]:
        if item.kind == "task":
            item.postponements = moves.get(item.id, 0)
            item.homework_ready = item.id in homework
    for name in muted_sources(repo):
        if name in out.sources:
            out.sources[name].muted = True
    out.guest = GuestOut.from_status(current_status(repo, settings, clock.now()))
    tz = ZoneInfo(settings.timezone)
    out.pencilled = [
        PencilledOut.from_block(b)
        for b in get_pencilled(repo, settings, clock)
        if b.start.astimezone(tz).date() == result.date
    ]
    if day is None or day == clock.now().astimezone(ZoneInfo(settings.timezone)).date():
        out.tripwires = [
            FiredTripwireOut(id=t.id, text=t.text, fired_at=t.fired_at, fired_value=t.fired_value)
            for t in repo.list_unshown_tripwires()
            if t.fired_at is not None
        ]
    return out
