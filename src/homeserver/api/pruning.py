"""GET /admin/pruning and POST /admin/pruning/{key}: the pruning review and one-tap answers.

Both need the admin scope (see core.auth). `key` is `source:<name>` or `screen:<name>`.
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.pruning_admin import admin_view, parse_key, record_answer
from homeserver.store.repo import Repository

router = APIRouter(prefix="/admin/pruning")


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["keep", "mute", "retire"]


@router.get("")
def get_pruning(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    clock: Clock = request.app.state.clock
    return admin_view(repo, clock.now())


@router.post("/{key}", status_code=204)
def answer_pruning(
    key: str, body: AnswerIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    parsed = parse_key(key)
    if parsed is None:
        raise HTTPException(status_code=404, detail="unknown pruning key")
    clock: Clock = request.app.state.clock
    now = clock.now()
    kind, name = parsed
    if not any(r["kind"] == kind and r["name"] == name for r in admin_view(repo, now)["rows"]):
        raise HTTPException(status_code=404, detail="no such source or screen in the review")
    record_answer(repo, kind, name, body.verdict, now)
    repo.session.commit()
    return Response(status_code=204)
