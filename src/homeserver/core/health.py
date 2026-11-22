from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository

router = APIRouter()


def get_db_status(request: Request) -> str:
    """Ping the database; "up" when reachable, "down" otherwise."""
    with Session(request.app.state.engine) as session:
        return "up" if Repository(session).ping() else "down"


@router.get("/health")
def health(db: Annotated[str, Depends(get_db_status)]) -> JSONResponse:
    code = 200 if db == "up" else 503
    return JSONResponse({"status": "ok", "db": db}, status_code=code)
