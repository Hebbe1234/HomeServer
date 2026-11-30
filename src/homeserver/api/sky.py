from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sky import SkyTonight, get_sky_tonight
from homeserver.store.repo import Repository

router = APIRouter()


class SkyTonightOut(BaseModel):
    kind: Literal["aurora", "stars"]
    window_start: datetime
    window_end: datetime
    max_kp: float | None
    cloud_pct: float
    moon_phase: str
    moon_illumination: float
    moon_set: datetime | None
    free: bool

    @classmethod
    def from_result(cls, r: SkyTonight) -> "SkyTonightOut":
        return cls(**vars(r))


def build_sky_tonight(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any] | None:
    """The REST body (also used by the MCP tool); None when there is nothing to show."""
    result = get_sky_tonight(repo, settings, clock)
    return None if result is None else SkyTonightOut.from_result(result).model_dump(mode="json")


@router.get("/sky-tonight", response_model=SkyTonightOut | None)
def sky_tonight(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any] | None:
    """Tonight's aurora chance (Kp high enough in a dark, clear window) or, when enabled, a clear
    starry night; null when there is nothing worth showing. `free` is false when a calendar
    event overlaps the window."""
    return build_sky_tonight(repo, request.app.state.settings, request.app.state.clock)
