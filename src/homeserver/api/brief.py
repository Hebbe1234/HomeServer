from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from homeserver.api.unblock import sunday_unblock_line
from homeserver.api.weather import get_repo
from homeserver.brief import (
    CONDITIONS,
    brief_heads_up,
    brief_lead,
    brief_schedule,
    render_brief_text,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.podcast import todays_audio_url
from homeserver.queries import get_brief
from homeserver.store.repo import Repository

router = APIRouter()


class BriefWeatherOut(BaseModel):
    temperature_c: float
    weather_code: int


class BriefItemOut(BaseModel):
    time: str | None
    title: str


class BriefLoanOut(BaseModel):
    title: str
    due: date
    days_left: int


class SectionWeather(BaseModel):
    temperature_c: float
    weather_code: int
    condition: str
    wind_kmh: float | None
    high_c: float | None
    low_c: float | None
    hint: str | None  # "umbrella" or "warm"


class ScheduleEntry(BaseModel):
    time: str | None  # local HH:MM; null for all-day events and tasks without a time
    title: str
    kind: str  # "event" or "task"


class BriefSections(BaseModel):
    lead: str
    weather: SectionWeather | None
    schedule: list[ScheduleEntry]
    heads_up: list[str]


class Brief(BaseModel):
    """Today's brief.

    `text` is a ready-made summary of at most six lines. `sections` has the same data in parts
    for rendering or rephrasing: `lead` (one sentence), `weather` (current temperature, today's
    high/low from stored observations, wind, `hint` "umbrella" or "warm", or null), `schedule`
    (`time`, `title`, `kind` of "event" or "task"; timed first, then all-day, then tasks) and
    `heads_up` (commute, birthdays, library, power, sky and side quest lines; not capped). A
    source that failed or is stale is named in `sections_missing`. `date`, `text` and `as_of` are
    stable.
    """

    date: date
    weather: BriefWeatherOut | None
    events: list[BriefItemOut]
    tasks_due: list[BriefItemOut]
    tasks_overdue_count: int
    library_due_soon: list[BriefLoanOut]
    sections_missing: list[str]
    text: str
    as_of: datetime
    sections: BriefSections
    audio_url: str | None = None  # today's spoken brief (MP3) when it has been made


def build_brief(
    repo: Repository, settings: Settings, clock: Clock, unblock: str | None = None
) -> Brief:
    """`unblock` is the Sunday Unblock desk line (see `sunday_unblock_line`), if any."""
    result = get_brief(repo, settings, clock)
    result = replace(result, unblock=unblock)
    return Brief(
        date=result.date,
        weather=BriefWeatherOut(
            temperature_c=result.weather.temperature_c, weather_code=result.weather.weather_code
        )
        if result.weather
        else None,
        events=[BriefItemOut(time=e.time, title=e.title) for e in result.events],
        tasks_due=[BriefItemOut(time=t.time, title=t.title) for t in result.tasks_due],
        tasks_overdue_count=result.tasks_overdue_count,
        library_due_soon=[
            BriefLoanOut(title=x.title, due=x.due, days_left=x.days_left)
            for x in result.library_due_soon
        ],
        sections_missing=result.sections_missing,
        text=render_brief_text(result),
        as_of=clock.now(),
        sections=BriefSections(
            lead=brief_lead(result),
            weather=SectionWeather(
                temperature_c=result.weather.temperature_c,
                weather_code=result.weather.weather_code,
                condition=CONDITIONS.get(result.weather.weather_code, "unknown conditions"),
                wind_kmh=result.weather.wind_kmh,
                high_c=result.weather.high_c,
                low_c=result.weather.low_c,
                hint=result.weather.hint,
            )
            if result.weather
            else None,
            schedule=[ScheduleEntry(time=t, title=n, kind=k) for t, n, k in brief_schedule(result)],
            heads_up=brief_heads_up(result),
        ),
    )


@router.get("/brief")
async def brief(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Brief:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    line = await sunday_unblock_line(settings, clock.now())
    result = await run_in_threadpool(build_brief, repo, settings, clock, line)
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    result.audio_url = todays_audio_url(Path(settings.spoken_brief_dir), today)
    return result
