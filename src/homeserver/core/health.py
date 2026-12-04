from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from homeserver.queries import get_source_statuses

router = APIRouter()


def get_db_status(request: Request) -> str:
    """Ping the database; "up" when reachable, "down" otherwise."""
    with request.app.state.open_repo() as repo:
        return "up" if repo.ping() else "down"


def is_unhealthy(stale: bool, last_error: str | None) -> bool:
    """Stale or failed; the neutral "unconfigured" note (a source without keys) is not a failure."""
    return stale or (last_error is not None and last_error != "unconfigured")


def get_degraded_sources(request: Request) -> list[str]:
    """Names of sources that are stale or whose last fetch failed ([] if the DB is unreachable)."""
    registry = request.app.state.registry
    try:
        with request.app.state.open_repo() as repo:
            statuses = get_source_statuses(repo, request.app.state.clock, registry.all())
    except SQLAlchemyError:
        return []  # the DB check reports "down" on its own
    return [s.source for s in statuses if is_unhealthy(s.stale, s.last_error)]


@router.get("/health")
def health(
    db: Annotated[str, Depends(get_db_status)],
    degraded: Annotated[list[str], Depends(get_degraded_sources)],
) -> JSONResponse:
    if db != "up":
        return JSONResponse({"status": "down", "db": db}, status_code=503)
    body: dict[str, Any] = {
        "status": "degraded" if degraded else "ok",
        "db": db,
        "sources": {"degraded": degraded},
    }
    return JSONResponse(body, status_code=200)
