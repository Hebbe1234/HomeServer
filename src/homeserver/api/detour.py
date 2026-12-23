from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.commute import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.detour_today import DetourStop, get_detours
from homeserver.store.repo import Repository

router = APIRouter()


class DetourOut(BaseModel):
    place: str
    tasks: list[str]
    extra_minutes: float  # extra drive home versus the direct route
    stop: list[str]  # places within ~150 m of each other, one stop (this place included)

    @classmethod
    def from_result(cls, d: DetourStop) -> "DetourOut":
        return cls(place=d.place, tasks=d.tasks, extra_minutes=d.extra_minutes, stop=d.stop)


def build_detours(repo: Repository, settings: Settings, clock: Clock) -> list[DetourOut]:
    return [DetourOut.from_result(d) for d in get_detours(repo, settings, clock)]


@router.get("/detour")
def detour(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> list[DetourOut]:
    """Errands that cost almost nothing on the drive home today (from 15:00 on work days).
    Empty when there are none or when TomTom is unavailable."""
    return build_detours(repo, request.app.state.settings, request.app.state.clock)
