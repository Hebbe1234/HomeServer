from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.queries import SourceStatusResult, get_source_statuses
from homeserver.sources.base import SourceRegistry
from homeserver.store.repo import Repository

router = APIRouter()


class SourceStatusOut(BaseModel):
    source: str
    last_success: datetime | None
    last_error: str | None
    last_attempt: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: SourceStatusResult) -> "SourceStatusOut":
        return cls(
            source=result.source,
            last_success=result.last_success,
            last_error=result.last_error,
            last_attempt=result.last_attempt,
            stale=result.stale,
        )


@router.get("/sources")
def list_sources(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[SourceStatusOut]:
    registry: SourceRegistry = request.app.state.registry
    clock: Clock = request.app.state.clock
    return [
        SourceStatusOut.from_result(r) for r in get_source_statuses(repo, clock, registry.all())
    ]
