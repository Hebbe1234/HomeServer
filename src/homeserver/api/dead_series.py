"""GET /dead-series and POST /dead-series/{series}/answer: dying recurring series, one-tap answers.

`end` and `fortnightly` file a Todoist task ("End series: Thursday Gym"); `keep` only silences the
series for a quarter. Answering the same way twice does nothing the second time. The calendar is
never written.
"""

from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.dead_series_admin import pending, snapshot_candidates, task_text
from homeserver.sources.todoist.client import TodoistWriteError, create_task
from homeserver.store.repo import Repository

router = APIRouter(prefix="/dead-series")

TIMEOUT_SECONDS = 15.0


class CandidateOut(BaseModel):
    series_id: str
    name: str
    bad: int
    window: int
    last_held: str | None
    evidence: str


class DeadSeriesOut(BaseModel):
    candidates: list[CandidateOut]


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Literal["keep", "fortnightly", "end"]


@router.get("")
def get_dead_series(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> DeadSeriesOut:
    clock: Clock = request.app.state.clock
    return DeadSeriesOut(candidates=[CandidateOut(**c) for c in pending(repo, clock.now())])


@router.post("/{series_id}/answer", status_code=204)
async def answer_dead_series(
    series_id: str,
    body: AnswerIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> Response:
    candidate = next((c for c in snapshot_candidates(repo) if c["series_id"] == series_id), None)
    if candidate is None:
        raise HTTPException(status_code=404, detail="no such dying series")
    clock: Clock = request.app.state.clock
    now = clock.now()
    previous = repo.list_series_answers().get(series_id)
    if previous is not None and previous[0] == body.answer and previous[2] > now:
        return Response(status_code=204)  # already answered this way
    text = task_text(body.answer, candidate["name"])
    if text is not None:
        settings: Settings = request.app.state.settings
        if settings.todoist_token is None:
            raise HTTPException(status_code=503, detail="todoist is not configured")
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                await create_task(
                    client,
                    settings.todoist_token.get_secret_value(),
                    text,
                    candidate["evidence"],
                )
        except TodoistWriteError:
            raise HTTPException(status_code=502, detail="todoist request failed") from None
    repo.set_series_answer(series_id, body.answer, now)
    repo.session.commit()
    return Response(status_code=204)
