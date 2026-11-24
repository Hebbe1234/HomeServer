from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ServerHealthResult, get_server_health
from homeserver.sources.base import SourceRegistry
from homeserver.store.repo import Repository

router = APIRouter()


class ProblemOut(BaseModel):
    check: str
    level: Literal["warn", "critical"]
    message: str


class ServerHealth(BaseModel):
    status: Literal["ok", "warn", "critical"]
    problems: list[ProblemOut]
    metrics: dict[str, Any] | None
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: ServerHealthResult) -> "ServerHealth":
        return cls(
            status=result.status,
            problems=[
                ProblemOut(check=p.check, level=p.level, message=p.message) for p in result.problems
            ],
            metrics=result.metrics,
            as_of=result.as_of,
            stale=result.stale,
        )


@router.get("/server/health")
def server_health(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ServerHealth:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    registry: SourceRegistry = request.app.state.registry
    return ServerHealth.from_result(get_server_health(repo, settings, clock, registry.all()))
