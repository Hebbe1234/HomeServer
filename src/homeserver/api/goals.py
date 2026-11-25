from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.goals import Status
from homeserver.queries import GoalProgress, get_goal_progress
from homeserver.store.repo import Goal, GoalEntry, Repository

router = APIRouter(prefix="/goals")


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    metric: str
    target: float
    unit: str | None = Field(default=None, max_length=20)
    period_start: date
    period_end: date


class GoalOut(BaseModel):
    id: int
    name: str
    metric: str
    target: float
    unit: str | None
    period_start: date
    period_end: date
    archived: bool


class EntryIn(BaseModel):
    amount: float
    entry_date: date | None = None
    note: str | None = None


class EntryOut(BaseModel):
    id: int
    goal_id: int
    amount: float
    entry_date: date
    note: str | None


class GoalProgressOut(BaseModel):
    id: int
    name: str
    metric: str
    unit: str | None
    period_start: date
    period_end: date
    target: float
    progress: float
    fraction: float
    expected_fraction: float
    projected_total: float
    days_left: int
    status: Status
    stale: bool

    @classmethod
    def from_result(cls, result: GoalProgress) -> "GoalProgressOut":
        return cls(**vars(result))


def _goal_out(g: Goal) -> GoalOut:
    return GoalOut(
        id=g.id,
        name=g.name,
        metric=g.metric,
        target=g.target,
        unit=g.unit,
        period_start=g.period_start,
        period_end=g.period_end,
        archived=g.archived,
    )


def _entry_out(e: GoalEntry) -> EntryOut:
    return EntryOut(
        id=e.id, goal_id=e.goal_id, amount=e.amount, entry_date=e.entry_date, note=e.note
    )


@router.post("", status_code=201)
def add_goal(
    body: GoalIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> GoalOut:
    clock: Clock = request.app.state.clock
    try:
        goal = repo.add_goal(
            body.name,
            body.metric,
            body.target,
            body.unit,
            body.period_start,
            body.period_end,
            clock.now(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _goal_out(goal)


@router.get("")
def list_goals(repo: Annotated[Repository, Depends(get_repo)]) -> list[GoalOut]:
    """Active (not archived) goals, oldest first."""
    return [_goal_out(g) for g in repo.list_goals()]


@router.get("/progress")
def goal_progress(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[GoalProgressOut]:
    """Progress and pace of the active goals, computed from the sources."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [GoalProgressOut.from_result(g) for g in get_goal_progress(repo, settings, clock)]


@router.post("/{goal_id}/entries", status_code=201)
def add_entry(
    goal_id: int,
    body: EntryIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> EntryOut:
    clock: Clock = request.app.state.clock
    if repo.get_goal(goal_id) is None:
        raise HTTPException(status_code=404, detail="unknown goal")
    when = body.entry_date or clock.now().date()
    try:
        entry = repo.add_goal_entry(goal_id, body.amount, when, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _entry_out(entry)


@router.delete("/{goal_id}", status_code=204)
def archive_goal(goal_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    if not repo.archive_goal(goal_id):
        raise HTTPException(status_code=404, detail="unknown goal")
    repo.session.commit()
    return Response(status_code=204)
