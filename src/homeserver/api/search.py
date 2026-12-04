import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.search.query import DEFAULT_LIMIT, MAX_LIMIT, search
from homeserver.store.repo import Repository
from homeserver.wish_log import Outcome, WishLog

router = APIRouter()


class ResultOut(BaseModel):
    ref: str
    title: str
    snippet: str  # HTML-safe; matched words are wrapped in <mark>
    day: str | None
    page: str | None  # source page key (web/src/pages/registry.ts)


class GroupOut(BaseModel):
    source: str
    total: int
    results: list[ResultOut]


class SearchOut(BaseModel):
    query: str
    total: int
    groups: list[GroupOut]


def build_search(repo: Repository, q: str, source: str | None, limit: int) -> dict[str, Any]:
    """The REST body (also used by the MCP tool)."""
    return search(repo.session, q, source, limit)


@router.get("/search", response_model=SearchOut)
def get_search(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    q: Annotated[
        str, Query(description="Words to find; a blank or 1-character q gives nothing")
    ] = "",
    source: Annotated[str | None, Query(description="Only this source")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Per source")] = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Full-text search (Danish stemming, accent-insensitive, typo tolerant) over everything the
    hub stores, grouped by source, newest first inside a group."""
    started = time.perf_counter()
    try:
        body = build_search(repo, q, source, limit)
    except Exception:
        _record(request, "error", started, q)
        raise
    _record(request, "empty" if body["total"] == 0 else "ok", started, q)
    return body


def _record(request: Request, outcome: Outcome, started: float, q: str) -> None:
    wish_log: WishLog | None = getattr(request.app.state, "wish_log", None)
    if wish_log is not None:
        ms = int((time.perf_counter() - started) * 1000)
        wish_log.record("search", "search", outcome, ms, q)
