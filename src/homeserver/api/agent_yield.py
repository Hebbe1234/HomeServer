from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.agent_yield import YieldResult
from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_agent_yield
from homeserver.store.repo import Repository

router = APIRouter()


class RunYieldOut(BaseModel):
    agent: str
    start: datetime
    end: datetime
    running: bool
    exit_code: int | None
    tokens: int
    merged_prs: int
    closed_issues: int
    created_issues: int
    shipped: int
    tokens_per_shipped: int | None
    overlap: bool
    idle_burn: bool


class WeekYieldOut(BaseModel):
    week_start: date
    runs: int
    tokens: int
    merged_prs: int
    closed_issues: int
    created_issues: int
    tokens_per_merged_pr: int | None
    idle_burn_runs: int


class AgentYieldOut(BaseModel):
    agent: str
    runs: int
    tokens: int
    merged_prs: int
    closed_issues: int
    created_issues: int
    tokens_per_merged_pr: int | None
    idle_burn_runs: int
    skipped_ticks: int
    weeks: list[WeekYieldOut]


class AgentYieldResponse(BaseModel):
    approximate: bool
    note: str
    runs: list[RunYieldOut]
    agents: list[AgentYieldOut]

    @classmethod
    def from_result(cls, result: YieldResult) -> "AgentYieldResponse":
        return cls(
            approximate=result.approximate,
            note=result.note,
            runs=[RunYieldOut(**vars(r)) for r in result.runs],
            agents=[
                AgentYieldOut(**{**vars(a), "weeks": [WeekYieldOut(**vars(w)) for w in a.weeks]})
                for a in result.agents
            ],
        )


@router.get("/agents/yield")
def agents_yield(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=365)] = 28,
) -> AgentYieldResponse:
    """Tokens and shipped counts per agent run and agent type; approximate by construction."""
    clock: Clock = request.app.state.clock
    settings: Settings = request.app.state.settings
    return AgentYieldResponse.from_result(get_agent_yield(repo, settings, clock, days))
