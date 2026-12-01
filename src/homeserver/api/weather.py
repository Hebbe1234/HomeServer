from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.forecast_skill import ForecastSkill, get_forecast_skill
from homeserver.queries import get_current_weather
from homeserver.store.repo import Repository

router = APIRouter()


class CurrentWeather(BaseModel):
    temperature_c: float
    wind_kmh: float
    weather_code: int
    as_of: datetime
    stale: bool


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/weather/current")
def current_weather(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> CurrentWeather:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_current_weather(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no weather data yet")
    return CurrentWeather(
        temperature_c=result.temperature_c,
        wind_kmh=result.wind_kmh,
        weather_code=result.weather_code,
        as_of=result.as_of,
        stale=result.stale,
    )


class VariableSkillOut(BaseModel):
    variable: str
    metric: str  # "mae" (lower is better) or "hit_rate" (higher is better)
    scores: dict[str, float]
    best: list[str]  # empty until enough data; more than one entry is a tie
    tie: bool
    best_days: dict[str, int]  # days each model was among the best of that day


class ForecastSkillOut(BaseModel):
    """Which weather model was closest to what was measured at home."""

    enough_data: bool
    days: int
    days_needed: int
    models: list[str]
    message: str
    variables: list[VariableSkillOut]
    note: str | None = None

    @classmethod
    def from_skill(cls, s: ForecastSkill) -> "ForecastSkillOut":
        return cls(
            enough_data=s.enough_data,
            days=s.days,
            days_needed=s.days_needed,
            models=s.models,
            message=s.message,
            note=s.note,
            variables=[
                VariableSkillOut(
                    variable=v.variable,
                    metric=v.metric,
                    scores=v.scores,
                    best=v.best,
                    tie=len(v.best) > 1,
                    best_days=v.best_days,
                )
                for v in s.variables
            ],
        )


@router.get("/weather/skill")
def weather_skill(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> ForecastSkillOut:
    return ForecastSkillOut.from_skill(
        get_forecast_skill(repo, request.app.state.settings, request.app.state.clock)
    )
