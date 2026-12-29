from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from homeserver.api.rhythms import _cache as overdue_cache
from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.fresh_start_state import (
    OfferClosed,
    OfferNotFound,
    OfferView,
    current_offer,
    drop_offer,
    restart_offer,
)
from homeserver.store.repo import Repository

router = APIRouter(prefix="/fresh-start")


def fresh_start_body(view: OfferView | None) -> dict[str, Any]:
    """The REST body (also the MCP tool's): `offer` is null when nothing is due."""
    if view is None:
        return {"offer": None}
    return {
        "offer": {
            "id": view.id,
            "kind": view.kind,
            "name": view.name,
            "days": view.days,
            "restart_target": view.restart_target,
            "landmark": {
                "kind": view.landmark_kind,
                "date": view.landmark_date.isoformat(),
                "label": view.landmark_label,
            },
            "message": view.message,
        }
    }


@router.get("")
def read_fresh_start(
    request: Request, repo: Annotated[Repository, Depends(get_repo)], preview: bool = False
) -> dict[str, Any]:
    """Today's fresh-start offer for a lapsed goal or rhythm, or `{"offer": null}`.
    With `preview` nothing is stored, and a not yet stored offer has a null id."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    view = current_offer(repo, settings, clock, store=not preview)
    if not preview:
        repo.session.commit()
    return fresh_start_body(view)


def _finish(repo: Repository, action: Any) -> Response:
    try:
        action()
    except OfferNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except OfferClosed as exc:
        repo.session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    repo.session.commit()
    return Response(status_code=204)


@router.post("/{offer_id}/restart", status_code=204)
def restart(
    offer_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """Restart: a goal gets a new window at the smaller target (the old one is archived), a
    rhythm gets a fresh clock. 409 when the offer was already answered."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    res = _finish(repo, lambda: restart_offer(repo, settings, clock, offer_id))
    overdue_cache(request).clear()  # a rhythm restart changes the overdue list
    return res


@router.post("/{offer_id}/drop", status_code=204)
def drop(
    offer_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """Let it go: the item is never offered again. 409 when already answered."""
    clock: Clock = request.app.state.clock
    return _finish(repo, lambda: drop_offer(repo, clock, offer_id))
