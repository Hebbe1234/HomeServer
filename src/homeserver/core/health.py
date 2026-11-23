from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from homeserver.queries import get_source_statuses
from homeserver.store.repo import Repository

router = APIRouter()


def get_db_status(request: Request) -> str:
    """Ping the database; "up" when reachable, "down" otherwise."""
    with Session(request.app.state.engine) as session:
        return "up" if Repository(session).ping() else "down"


def get_degraded_sources(request: Request) -> list[str]:
    """Names of sources that are stale or whose last fetch failed ([] if the DB is unreachable)."""
    registry = request.app.state.registry
    try:
        with Session(request.app.state.engine) as session:
            statuses = get_source_statuses(
                Repository(session), request.app.state.clock, registry.all()
            )
    except SQLAlchemyError:
        return []  # the DB check reports "down" on its own
    return [s.source for s in statuses if s.stale or s.last_error is not None]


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
