from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.box_pet import BoxPet, Mood
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_box_pet
from homeserver.sources.base import SourceRegistry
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

    @classmethod
    def from_pet(cls, pet: BoxPet, as_of: datetime) -> "PetOut":
        return cls(
            mood=pet.mood,
            cause=pet.cause,
            meters=[MeterOut(name=m.name, ok=m.ok, reason=m.reason) for m in pet.meters],
            as_of=as_of,
        )


@router.get("/pet")
def get_pet(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> PetOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    registry: SourceRegistry = request.app.state.registry
    pet = get_box_pet(repo, settings, clock, registry.all())
    return PetOut.from_pet(pet, clock.now())
