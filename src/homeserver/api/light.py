from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.light import LightResult, Status, get_light
from homeserver.store.repo import Repository

router = APIRouter()


class LightOut(BaseModel):
    """Today's best daylight slot. The slot fields are set only when `status` is `slot`."""

    status: Status
    daylight_hours: float | None = None
    text: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    cloud_pct: float | None = None
    free_minutes: int | None = None

    @classmethod
    def from_result(cls, r: LightResult) -> "LightOut":
        s = r.slot
        return cls(
            status=r.status,
            daylight_hours=None if r.daylight_hours is None else round(r.daylight_hours, 2),
            text=r.text,
            starts_at=s.starts_at if s else None,
            ends_at=s.ends_at if s else None,
            cloud_pct=s.cloud_pct if s else None,
            free_minutes=s.free_minutes if s else None,
        )


def build_light(repo: Repository, settings: Settings, clock: Clock) -> LightOut:
    return LightOut.from_result(get_light(repo, settings, clock))


@router.get("/light")
def light(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> LightOut:
    """The best free daylight slot today (least cloud, then longest) on a short winter day."""
    return build_light(repo, request.app.state.settings, request.app.state.clock)
