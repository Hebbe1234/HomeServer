from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sealed_state import (
    SealedConflict,
    SealedNotFound,
    SealedView,
    get_sealed,
    rate_sealed,
    reveal_sealed,
    swap_sealed,
    veto_sealed,
)
from homeserver.store.repo import Repository

router = APIRouter(prefix="/sealed")


def sealed_body(view: SealedView | None) -> dict[str, Any]:
    """The REST body (also the MCP tool's): masked fields only until the evening is revealed."""
    if view is None:
        return {"sealed": None}
    body: dict[str, Any] = {
        "id": view.id,
        "label": view.label,
        "date": view.date.isoformat(),
        "reveal_at": view.reveal_at.isoformat(),
        "status": view.status,
        "alternatives_left": view.alternatives_left,
    }
    if view.event is not None:
        body["event"] = view.event
        body["alternatives"] = view.alternatives or []
        body["travel_seconds"] = view.travel_seconds
        if view.rating is not None:
            body["rating"] = view.rating
    return {"sealed": body}


@router.get("")
def read_sealed(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """This month's sealed evening: label, date, reveal time and status until the reveal, then
    the full event with travel time. `sealed` is null when there is none."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return sealed_body(get_sealed(repo, settings, clock))


def _run(repo: Repository, action: Any) -> dict[str, Any]:
    try:
        view = action()
    except SealedNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except SealedConflict as exc:
        repo.session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    repo.session.commit()
    return sealed_body(view)


@router.post("/{sealed_id}/reveal")
def reveal(
    sealed_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Unseal early (409 when already revealed or vetoed)."""
    s, c = request.app.state.settings, request.app.state.clock
    return _run(repo, lambda: reveal_sealed(repo, s, c, sealed_id))


@router.post("/{sealed_id}/swap")
def swap(
    sealed_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Promote the next alternative (409 once none is left); stays sealed unless revealed."""
    s, c = request.app.state.settings, request.app.state.clock
    return _run(repo, lambda: swap_sealed(repo, s, c, sealed_id))


@router.post("/{sealed_id}/veto")
def veto(
    sealed_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Drop this month's evening; idempotent."""
    s, c = request.app.state.settings, request.app.state.clock

    return _run(repo, lambda: veto_sealed(repo, s, c, sealed_id))


class RateBody(BaseModel):
    rating: int = Field(ge=1, le=3)


@router.post("/{sealed_id}/rate")
def rate(
    sealed_id: int,
    body: RateBody,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> dict[str, Any]:
    """Rate the evening 1-3 thumbs once it has started (409 unless revealed, 409 when rated)."""
    s, c = request.app.state.settings, request.app.state.clock
    return _run(repo, lambda: rate_sealed(repo, s, c, sealed_id, body.rating))
