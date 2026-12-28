from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

from homeserver.api.weather import get_repo
from homeserver.ark import ark_link
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.nature import NatureResult, Status, get_nature
from homeserver.store.repo import Repository

router = APIRouter()


class TopSpeciesOut(BaseModel):
    species: str  # the Latin name; also the key for the Ark article
    count: int
    nearest_km: float
    name_da: str | None = None  # the Danish name, when known; show it in preference to `species`
    ark_url: str | None = None  # the local article for the species; Ark on only

    @model_serializer(mode="wrap")
    def _drop_absent_optionals(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("ark_url") is None:
            data.pop("ark_url", None)  # Ark off: the payload is exactly what it was before
        if data.get("name_da") is None:
            data.pop("name_da", None)
        return data


class NatureOut(BaseModel):
    """Birds logged near home in the last two weeks (GBIF lags by about ten days)."""

    status: Status
    as_of: datetime | None = None
    notable: str | None = None
    top_species: list[TopSpeciesOut] = []
    note: str | None = None

    @classmethod
    def from_result(cls, r: NatureResult) -> "NatureOut":
        return cls(
            status=r.status,
            as_of=r.as_of,
            notable=r.notable,
            top_species=[TopSpeciesOut(**vars(t)) for t in r.top_species],
            note=r.note,
        )


def build_nature(repo: Repository, settings: Settings, clock: Clock) -> NatureOut:
    out = NatureOut.from_result(get_nature(repo, settings, clock))
    for species in out.top_species:
        species.ark_url = ark_link(settings.ark_url, species.species, "da")
    return out


@router.get("/nature")
def nature(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> NatureOut:
    """The notable bird line, this fortnight's top species and when the source last fetched."""
    return build_nature(repo, request.app.state.settings, request.app.state.clock)
