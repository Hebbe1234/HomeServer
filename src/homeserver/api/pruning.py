"""GET /admin/pruning and POST /admin/pruning/{key}: the pruning review and one-tap answers.

Both need the admin scope (see core.auth). `key` is `source:<name>` or `screen:<name>`.
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pruning_admin import admin_view, file_retire_issue, parse_key, record_answer
from homeserver.sources.github.admin import GithubAdminClient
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
async def answer_pruning(
    key: str, body: AnswerIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    parsed = parse_key(key)
    if parsed is None:
        raise HTTPException(status_code=404, detail="unknown pruning key")
    clock: Clock = request.app.state.clock
    now = clock.now()
    kind, name = parsed
    row = next(
        (r for r in admin_view(repo, now)["rows"] if r["kind"] == kind and r["name"] == name),
        None,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="no such source or screen in the review")
    record_answer(repo, kind, name, body.verdict, now)
    repo.session.commit()
    settings: Settings = request.app.state.settings
    if body.verdict == "retire" and settings.github_admin_token is not None:
        async with GithubAdminClient(
            settings.github_admin_token.get_secret_value(), settings.github_repo
        ) as client:
            if await file_retire_issue(client, repo, row) is not None:
                repo.session.commit()
    return Response(status_code=204)
