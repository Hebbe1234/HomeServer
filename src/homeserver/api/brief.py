from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.brief import render_brief_text
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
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


class Brief(BaseModel):
    date: date
    weather: BriefWeatherOut | None
    events: list[BriefItemOut]
    tasks_due: list[BriefItemOut]
    tasks_overdue_count: int
    library_due_soon: list[BriefLoanOut]
    sections_missing: list[str]
    text: str
    as_of: datetime


def build_brief(repo: Repository, settings: Settings, clock: Clock) -> Brief:
    result = get_brief(repo, settings, clock)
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
    )


@router.get("/brief")
def brief(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Brief:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return build_brief(repo, settings, clock)
