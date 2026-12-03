from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pencilled import PencilledBlock, get_pencilled
from homeserver.store.repo import Repository

router = APIRouter(prefix="/pencilled")


class PencilledOut(BaseModel):
    task_id: str
    title: str
    start: datetime
    end: datetime

    @classmethod
    def from_block(cls, b: PencilledBlock) -> "PencilledOut":
        return cls(task_id=b.task_id, title=b.title, start=b.start, end=b.end)


@router.get("")
def list_pencilled(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[PencilledOut]:
    """Tasks pencilled into the free gaps of the next two weeks (read-only suggestions)."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [PencilledOut.from_block(b) for b in get_pencilled(repo, settings, clock)]
