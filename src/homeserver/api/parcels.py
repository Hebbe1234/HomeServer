from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Parcel, Repository

router = APIRouter(prefix="/parcels")

Number = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class ParcelIn(BaseModel):
    number: Number
    label: str = Field(default="", max_length=200)


class ParcelPatch(BaseModel):
    label: str | None = Field(default=None, max_length=200)
    carrier: str | None = Field(default=None, max_length=64)
    archived: bool | None = None


class ParcelOut(BaseModel):
    id: int
    tracking_number: str
    carrier: str | None
    label: str
    status: str
    status_text: str | None
    eta: datetime | None
    last_event_at: datetime | None
    delivered_at: datetime | None
    archived: bool
    created_at: datetime

    @classmethod
    def from_parcel(cls, p: Parcel) -> "ParcelOut":
        return cls(**p.__dict__)


@router.get("")
def list_parcels(repo: Annotated[Repository, Depends(get_repo)]) -> list[ParcelOut]:
    """Parcels, active first (undelivered, delivered, then archived)."""
    return [ParcelOut.from_parcel(p) for p in repo.list_parcels()]


@router.post("", status_code=201)
def add_parcel(
    body: ParcelIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> ParcelOut:
    clock: Clock = request.app.state.clock
    parcel = repo.add_parcel(body.number, body.label.strip(), clock.now())
    if parcel is None:
        raise HTTPException(status_code=409, detail="this tracking number is already followed")
    repo.session.commit()
    return ParcelOut.from_parcel(parcel)


@router.patch("/{parcel_id}")
def patch_parcel(
    parcel_id: int, body: ParcelPatch, repo: Annotated[Repository, Depends(get_repo)]
) -> ParcelOut:
    # An explicit null clears the carrier; label and archived are never null.
    changes = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k == "carrier"
    }
    parcel = repo.update_parcel(parcel_id, changes)
    if parcel is None:
        raise HTTPException(status_code=404, detail="unknown parcel")
    repo.session.commit()
    return ParcelOut.from_parcel(parcel)


@router.delete("/{parcel_id}", status_code=204)
def delete_parcel(parcel_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    if not repo.delete_parcel(parcel_id):
        raise HTTPException(status_code=404, detail="unknown parcel")
    repo.session.commit()
    return Response(status_code=204)
