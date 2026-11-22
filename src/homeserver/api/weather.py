from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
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
    with Session(request.app.state.engine) as session:
        yield Repository(session)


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
