from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.edition_job import todays_edition
from homeserver.store.repo import Repository

router = APIRouter()


def build_edition_out(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    if not settings.edition_enabled:
        return {"available": False, "message": "The Edition is not enabled."}
    return todays_edition(repo, settings, clock)


@router.get("/edition")
def edition(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """Today's Edition, frozen at 06:30; `available: false` with a message before it is built."""
    settings: Settings = request.app.state.settings
    if not settings.edition_enabled:
        raise HTTPException(status_code=404, detail="the edition is not enabled")
    return build_edition_out(repo, settings, request.app.state.clock)
