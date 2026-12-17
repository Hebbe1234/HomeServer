from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.queries import dismiss_breaking_news, get_breaking_news
from homeserver.store.repo import Repository

router = APIRouter(prefix="/news")


@router.get("/breaking")
def breaking(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """Active breaking items (published within 3 h, not dismissed), newest first."""
    clock: Clock = request.app.state.clock
    return get_breaking_news(repo, clock)


@router.post("/breaking/{ident}/dismiss")
def dismiss(
    ident: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Hide the item for every client for 24 hours; repeating is harmless, an unknown id is 404."""
    clock: Clock = request.app.state.clock
    if not dismiss_breaking_news(repo, clock, ident):
        raise HTTPException(status_code=404, detail="unknown breaking-news item")
    repo.session.commit()
    return {"id": ident, "dismissed": True}
