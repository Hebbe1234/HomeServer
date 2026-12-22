"""GET /admin/backlog/search?q=: look an idea up in the backlog map before proposing it.

Admin scope (see core.auth). Same payload as the `search_backlog` MCP tool.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from homeserver.api.films import get_repo
from homeserver.backlog import backlog_search_out
from homeserver.store.repo import Repository

router = APIRouter(prefix="/admin/backlog")


@router.get("/search")
def search(
    q: Annotated[str, Query(min_length=1, max_length=200)],
    repo: Annotated[Repository, Depends(get_repo)],
    limit: Annotated[int, Query(ge=1, le=50)] = 5,
) -> dict[str, Any]:
    return backlog_search_out(repo, q, limit)
