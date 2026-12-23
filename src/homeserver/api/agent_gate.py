from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_agent_gate_budget
from homeserver.store.repo import Repository

router = APIRouter()


class AgentGateBudget(BaseModel):
    verdict: Literal["green", "amber", "red"]
    reason: str
    five_hour_tokens: int
    week_tokens: int


@router.get("/agent-gate/budget")
def agent_gate_budget(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> AgentGateBudget:
    """Token-budget traffic light for the cron agents; numbers only, green when no limit is set."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    v = get_agent_gate_budget(repo, settings, clock)
    return AgentGateBudget(
        verdict=v.level,
        reason=v.reason,
        five_hour_tokens=v.five_hour_tokens,
        week_tokens=v.week_tokens,
    )
