from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository
from homeserver.sun_patch_today import Status, SunPatch, get_sun_patches, sun_patch_line

router = APIRouter()


class SunPatchItem(BaseModel):
    window: str
    starts_at: datetime
    ends_at: datetime
    minutes: int
    free: bool
    free_minutes: int
    free_from: datetime | None = None
    free_until: datetime | None = None

    @classmethod
    def from_patch(cls, p: SunPatch) -> "SunPatchItem":
        return cls(**p.__dict__)


class SunPatchOut(BaseModel):
    """Today's sun patches per window. `patches` is empty when the feature is off (`off`), no
    hourly sunlight is stored (`unknown`) or the day is grey (`none`)."""

    status: Status
    patches: list[SunPatchItem]
    text: str | None = None  # the one Day-screen and brief line; None unless a free sunny patch


def build_sun_patch(repo: Repository, settings: Settings, clock: Clock) -> SunPatchOut:
    result = get_sun_patches(repo, settings, clock)
    return SunPatchOut(
        status=result.status,
        patches=[SunPatchItem.from_patch(p) for p in result.patches],
        text=sun_patch_line(result, clock.now(), settings.timezone),
    )


@router.get("/sun-patch")
def sun_patch(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> SunPatchOut:
    """When the sun reaches each configured window today, and whether the calendar is free."""
    return build_sun_patch(repo, request.app.state.settings, request.app.state.clock)
