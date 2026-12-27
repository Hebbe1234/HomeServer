from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from homeserver.api.tasks import complete_task
from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.moot_state import (
    MootConflict,
    MootNotFound,
    MootView,
    get_open,
    get_row,
    mark_answered,
)
from homeserver.store.repo import Repository

router = APIRouter(prefix="/moot")


def moot_body(view: MootView | None) -> dict[str, Any]:
    """The REST body (also the MCP tool's): the open suggestion, or `moot: null`."""
    if view is None:
        return {"moot": None}
    return {
        "moot": {
            "id": view.id,
            "task_id": view.task_id,
            "title": view.title,
            "signal": view.signal,
            "why": view.why,
            "created_at": view.created_at.isoformat(),
        }
    }


@router.get("")
def read_moot(repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """The task the hub thinks is already done (and why), or null. Nothing is closed by reading."""
    return moot_body(get_open(repo))


def _open_row(repo: Repository, moot_id: int) -> Any:
    try:
        row = get_row(repo, moot_id)
    except MootNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    if row.status != "open":
        raise HTTPException(status_code=409, detail=f"suggestion {moot_id} is already {row.status}")
    return row


def _answer(repo: Repository, request: Request, row: Any, status: str) -> dict[str, Any]:
    clock: Clock = request.app.state.clock
    try:
        mark_answered(repo, row, status, clock.now())
    except MootConflict as exc:
        repo.session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from None
    repo.session.commit()
    return {"id": row.id, "task_id": row.task_id, "status": row.status}


@router.post("/{moot_id}/close")
async def close_moot(
    moot_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Complete the task in Todoist (the complete-task path) and mark the suggestion closed."""
    row = _open_row(repo, moot_id)
    try:
        await complete_task(row.task_id, request, repo)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise  # todoist unavailable: leave the suggestion open
    return _answer(repo, request, row, "closed")  # 404: the task is already gone


@router.post("/{moot_id}/keep")
def keep_moot(
    moot_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Keep the task: it stays open and is never suggested again."""
    return _answer(repo, request, _open_row(repo, moot_id), "kept")
