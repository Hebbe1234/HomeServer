from collections.abc import Sequence
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from homeserver.api.weather import get_repo
from homeserver.box_pet import BoxPet, Mood, StreakInfo, streak_and_accessories
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_box_pet
from homeserver.sources.base import Source, SourceRegistry
from homeserver.store.models import BoxPetDayRow
from homeserver.store.repo import Repository

router = APIRouter()


class MeterOut(BaseModel):
    name: str
    ok: bool | None
    reason: str | None


class PetOut(BaseModel):
    mood: Mood
    cause: str | None
    meters: list[MeterOut]
    as_of: datetime
    streak: int
    longest_streak: int
    accessories: list[str]

    @classmethod
    def from_pet(cls, pet: BoxPet, as_of: datetime, streak: StreakInfo) -> "PetOut":
        return cls(
            mood=pet.mood,
            cause=pet.cause,
            meters=[MeterOut(name=m.name, ok=m.ok, reason=m.reason) for m in pet.meters],
            as_of=as_of,
            streak=streak.streak,
            longest_streak=streak.longest,
            accessories=streak.accessories,
        )


def build_pet_out(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> PetOut:
    """The /pet payload; the MCP tool serves the same."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    rows = repo.session.scalars(select(BoxPetDayRow)).all()
    streak = streak_and_accessories([(r.day, r.healthy) for r in rows], today)
    return PetOut.from_pet(get_box_pet(repo, settings, clock, sources), now, streak)


@router.get("/pet")
def get_pet(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> PetOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    registry: SourceRegistry = request.app.state.registry
    return build_pet_out(repo, settings, clock, registry.all())
