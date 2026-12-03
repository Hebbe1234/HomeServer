from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Repository, Tripwire
from homeserver.tripwires import PredicateError, create_tripwire, vocabulary

router = APIRouter(prefix="/tripwires")


class TripwireIn(BaseModel):
    text: str = Field(max_length=500)
    predicate: dict[str, Any]
    rearm: bool = False


class TripwireOut(BaseModel):
    id: int
    text: str
    source: str
    predicate: dict[str, Any]
    created_at: datetime
    fired_at: datetime | None
    fired_value: float | None
    rearm: bool

    @classmethod
    def from_tripwire(cls, t: Tripwire) -> "TripwireOut":
        return cls(
            id=t.id,
            text=t.text,
            source=t.source,
            predicate=t.predicate,
            created_at=t.created_at,
            fired_at=t.fired_at,
            fired_value=t.fired_value,
            rearm=t.rearm,
        )


@router.get("/vocabulary")
def get_vocabulary() -> dict[str, Any]:
    """The sources, fields and comparators a predicate may use."""
    return vocabulary()


@router.post("", status_code=201)
def add_tripwire(
    body: TripwireIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> TripwireOut:
    clock: Clock = request.app.state.clock
    try:
        tripwire = create_tripwire(repo, body.text, body.predicate, body.rearm, clock.now())
    except PredicateError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return TripwireOut.from_tripwire(tripwire)


@router.get("")
def list_tripwires(
    repo: Annotated[Repository, Depends(get_repo)],
    state: Literal["open", "fired"] = "open",
) -> list[TripwireOut]:
    """Open (armed) or fired tripwires, oldest first; cancelled ones are not listed."""
    return [TripwireOut.from_tripwire(t) for t in repo.list_tripwires(state)]


@router.post("/{tripwire_id}/shown", status_code=204)
def mark_shown(
    tripwire_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """The Day screen showed this firing; it is not offered there again until it fires again."""
    clock: Clock = request.app.state.clock
    if not repo.mark_tripwire_shown(tripwire_id, clock.now()):
        raise HTTPException(status_code=404, detail="unknown or unfired tripwire")
    repo.session.commit()
    return Response(status_code=204)


@router.delete("/{tripwire_id}", status_code=204)
def cancel_tripwire(
    tripwire_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    clock: Clock = request.app.state.clock
    if not repo.cancel_tripwire(tripwire_id, clock.now()):
        raise HTTPException(status_code=404, detail="unknown tripwire")
    repo.session.commit()
    return Response(status_code=204)
