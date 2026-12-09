from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.priorities import Rulebook
from homeserver.priorities_mirror import build_priorities_mirror, parse_month
from homeserver.store.repo import Repository

router = APIRouter()


class PrioritiesMirrorOut(BaseModel):
    month: str
    enabled: bool
    has_data: bool
    text: str
    hours: dict[str, float]
    unmapped_hours: float
    goal_linked_hours: float
    tasks_without_hours: int


@router.get("/priorities/mirror")
def priorities_mirror(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    month: Annotated[str | None, Query(description="YYYY-MM; default the previous month")] = None,
) -> PrioritiesMirrorOut:
    """Stated versus revealed priorities for a month: hours per life area from calendar history
    and completed tasks, the unmapped remainder and the hours that went to goal-linked areas, as
    numbers and one plain sentence. 404 when no priorities rulebook is configured."""
    rulebook: Rulebook | None = request.app.state.rulebook
    if rulebook is None:
        raise HTTPException(status_code=404, detail="priorities are not configured")
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        target = parse_month(month, clock.now(), ZoneInfo(settings.timezone))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return PrioritiesMirrorOut.model_validate(
        build_priorities_mirror(repo, settings, rulebook, target)
    )
