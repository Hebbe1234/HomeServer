from typing import Annotated, Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.rainy_stockpile import StockpileOffer
from homeserver.rainy_stockpile_state import (
    add_offer,
    added_body,
    offer_for,
    pending_undo,
    prepare,
    radarr_service,
    undo_batch,
)
from homeserver.sources.arr.client import ArrFetchError
from homeserver.store.repo import Repository

router = APIRouter(prefix="/stockpile")


def offer_body(offer: StockpileOffer | None) -> dict[str, Any] | None:
    if offer is None:
        return None
    return {
        "text": offer.text,
        "total_gb": round(offer.total_gb, 1),
        "films": [
            {"tmdb_id": f.tmdb_id, "title": f.title, "size_gb": round(f.size_gb, 1)}
            for f in offer.films
        ],
    }


async def stockpile_body(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    """The REST body (also the MCP tool's): the current offer (null when none) and the films of
    the latest add that an undo would still remove. Nothing is added or changed by reading."""
    service = radarr_service(settings)
    offer = None
    prep = prepare(repo, settings, clock)
    if prep is not None and service is not None:
        async with httpx.AsyncClient() as client:
            offer = await offer_for(prep, client, service)
    return {"offer": offer_body(offer), "added": added_body(pending_undo(repo))}


@router.get("")
async def read_stockpile(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    return await stockpile_body(repo, request.app.state.settings, request.app.state.clock)


@router.post("/add")
async def add_stockpile(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Add the currently offered films to Radarr (monitored, searching at once)."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    service = radarr_service(settings)
    if not settings.rainy_stockpile_enabled:
        raise HTTPException(status_code=409, detail="the rainy-day stockpile is switched off")
    if service is None:
        raise HTTPException(status_code=503, detail="radarr is not configured")
    async with httpx.AsyncClient() as client:
        offer = await offer_for(prepare(repo, settings, clock), client, service)
        if offer is None:
            raise HTTPException(status_code=409, detail="there is nothing to add right now")
        try:
            rows = await add_offer(
                repo, settings, client, service, offer, clock.now(), ZoneInfo(settings.timezone)
            )
        except ArrFetchError:
            repo.session.commit()  # keep what was added before the failure, so undo finds it
            raise HTTPException(status_code=502, detail="radarr could not add the films") from None
    repo.session.commit()
    return {"added": added_body(rows)}


@router.post("/undo")
async def undo_stockpile(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Unmonitor and remove the latest add's films that are not downloaded yet."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    service = radarr_service(settings)
    if service is None:
        raise HTTPException(status_code=503, detail="radarr is not configured")
    if not pending_undo(repo):
        raise HTTPException(status_code=409, detail="there is nothing to undo")
    try:
        async with httpx.AsyncClient() as client:
            result = await undo_batch(repo, settings, client, service, clock.now())
    except ArrFetchError:
        repo.session.commit()
        raise HTTPException(status_code=502, detail="radarr could not undo the add") from None
    repo.session.commit()
    return result
