import asyncio
from datetime import datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.homework import HomeworkTask, homework_queue, skip_reason
from homeserver.sources.todoist.client import (
    TIMEOUT_SECONDS,
    TodoistTaskGone,
    TodoistWriteError,
    add_comment,
)
from homeserver.sources.todoist.source import SNAPSHOT_KIND
from homeserver.store.models import HomeworkAnswerRow
from homeserver.store.repo import Repository

router = APIRouter(prefix="/homework")

COMMENT_PREFIX = "Lektie: "
MAX_ANSWER_CHARS = 4000


class HomeworkItem(BaseModel):
    id: str
    content: str


class SkippedItem(BaseModel):
    id: str
    content: str
    skip_reason: str


class HomeworkOut(BaseModel):
    queue: list[HomeworkItem]
    skipped: list[SkippedItem]


class AnswerIn(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=MAX_ANSWER_CHARS)]


class AnswerOut(BaseModel):
    task_id: str
    comment_id: str
    answered_at: datetime


def _snapshot_tasks(repo: Repository) -> list[HomeworkTask]:
    record = repo.latest_record("todoist", SNAPSHOT_KIND)
    if record is None:
        return []
    return [
        HomeworkTask(
            id=t["id"],
            content=t["content"],
            labels=tuple(t.get("labels", [])),
            has_description=bool(t.get("has_description", False)),
        )
        for t in record.payload["tasks"]
    ]


def _skip_words(settings: Settings) -> list[str]:
    return [w.strip() for w in settings.homework_skip_words.split(",") if w.strip()]


def _forget_relabelled(repo: Repository, tasks: list[HomeworkTask], label: str) -> None:
    """Drop answers of tasks that no longer carry the label, so relabelling re-queues them."""
    wanted = label.casefold()
    unlabelled = {t.id for t in tasks if all(x.casefold() != wanted for x in t.labels)}
    if not unlabelled:
        return
    result = repo.session.execute(
        delete(HomeworkAnswerRow).where(HomeworkAnswerRow.task_id.in_(unlabelled))
    )
    if result.rowcount:  # type: ignore[attr-defined]
        repo.session.commit()


def answered_ids(repo: Repository) -> set[str]:
    return set(repo.session.scalars(select(HomeworkAnswerRow.task_id)))


def _load(repo: Repository, settings: Settings) -> tuple[list[HomeworkTask], set[str]]:
    tasks = _snapshot_tasks(repo)
    _forget_relabelled(repo, tasks, settings.homework_label)
    return tasks, answered_ids(repo)


@router.get("")
async def read_homework(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> HomeworkOut:
    """The `lektie` tasks waiting for research (at most 3, newest first) and the skipped ones."""
    settings: Settings = request.app.state.settings
    tasks, answered = await asyncio.to_thread(_load, repo, settings)
    result = homework_queue(
        tasks, answered, label=settings.homework_label, skip_words=_skip_words(settings)
    )
    return HomeworkOut(
        queue=[HomeworkItem(id=t.id, content=t.content) for t in result.queue],
        skipped=[
            SkippedItem(id=s.id, content=s.content, skip_reason=s.skip_reason)
            for s in result.skipped
        ],
    )


def _record_answer(repo: Repository, task_id: str, comment_id: str, now: datetime) -> bool:
    repo.session.add(HomeworkAnswerRow(task_id=task_id, answered_at=now, comment_id=comment_id))
    try:
        repo.session.commit()
    except IntegrityError:
        repo.session.rollback()
        return False
    return True


@router.post("/{task_id}/answer")
async def answer_homework(
    task_id: str,
    body: AnswerIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> AnswerOut:
    """Write the research as a Todoist comment on a queued task and remember it is answered.

    The only write besides the answer row: nothing else in Todoist changes. A task that is not
    labelled, not in the stored list or must be skipped is refused; an answered one is a 409.
    """
    settings: Settings = request.app.state.settings
    if settings.todoist_token is None:
        raise HTTPException(status_code=503, detail="todoist is not configured")
    tasks, answered = await asyncio.to_thread(_load, repo, settings)
    task = next((t for t in tasks if t.id == task_id), None)
    wanted = settings.homework_label.casefold()
    if task is None or all(x.casefold() != wanted for x in task.labels):
        raise HTTPException(status_code=404, detail="task is not in the homework queue")
    if task_id in answered:
        raise HTTPException(status_code=409, detail="task is already answered")
    if skip_reason(task, _skip_words(settings)) is not None:
        raise HTTPException(status_code=422, detail="task is on the skip list")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            comment_id = await add_comment(
                client,
                settings.todoist_token.get_secret_value(),
                task_id,
                COMMENT_PREFIX + body.text.strip(),
            )
    except TodoistTaskGone:
        raise HTTPException(status_code=404, detail="task is not in the homework queue") from None
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    now = request.app.state.clock.now()
    if not await asyncio.to_thread(_record_answer, repo, task_id, comment_id, now):
        raise HTTPException(status_code=409, detail="task is already answered")
    return AnswerOut(task_id=task_id, comment_id=comment_id, answered_at=now)
