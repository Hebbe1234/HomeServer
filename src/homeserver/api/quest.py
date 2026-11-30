from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.quest_state import (
    QuestConflict,
    QuestItem,
    QuestNotFound,
    QuestResult,
    accept_quest,
    get_quest,
    list_stamps,
    swap_quest,
    went_quest,
)
from homeserver.store.repo import Repository

router = APIRouter()


class QuestItemOut(BaseModel):
    id: int | None = None
    status: str | None = None
    title: str
    kind: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None
    url: str | None
    price: float | None
    reasons: list[str]
    can_swap: bool

    @classmethod
    def from_item(cls, item: QuestItem) -> "QuestItemOut":
        return cls(**vars(item))


class QuestOut(BaseModel):
    """`quest` is null (with a `reason`) when nothing fits the free time."""

    quest: QuestItemOut | None
    alternative: QuestItemOut | None = None
    reason: str | None = None

    @classmethod
    def from_result(cls, r: QuestResult) -> "QuestOut":
        return cls(
            quest=QuestItemOut.from_item(r.quest) if r.quest else None,
            alternative=QuestItemOut.from_item(r.alternative) if r.alternative else None,
            reason=r.reason,
        )


def build_quest(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    """The REST body (also used by the MCP tool); persists a new proposal."""
    body = QuestOut.from_result(get_quest(repo, settings, clock)).model_dump(mode="json")
    repo.session.commit()
    return body


@router.get("/quest")
def quest(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> QuestOut:
    """This period's side quest with one alternative, proposed on the first request after
    Sunday or Thursday."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return QuestOut.model_validate(build_quest(repo, settings, clock))


class StampsOut(BaseModel):
    stamps: list[QuestItemOut]
    month_count: int


@router.get("/quest/stamps")
def stamps(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> StampsOut:
    """The quests marked as went, newest first, and how many fall in the current month."""
    result = list_stamps(repo, request.app.state.settings, request.app.state.clock)
    return StampsOut(
        stamps=[QuestItemOut.from_item(i) for i in result.stamps], month_count=result.month_count
    )


def _run(repo: Repository, action: Any) -> QuestOut:
    try:
        result = action()
    except QuestNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except QuestConflict as exc:
        repo.session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    repo.session.commit()
    return QuestOut.from_result(result)


@router.post("/quest/{quest_id}/accept")
def accept(quest_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> QuestOut:
    return _run(repo, lambda: accept_quest(repo, quest_id))


@router.post("/quest/{quest_id}/swap")
def swap(
    quest_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> QuestOut:
    """Switch to the alternative; allowed once per period (a second swap is a 409)."""
    clock: Clock = request.app.state.clock
    return _run(repo, lambda: swap_quest(repo, clock, quest_id))


@router.post("/quest/{quest_id}/went")
def went(quest_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> QuestOut:
    return _run(repo, lambda: went_quest(repo, quest_id))
