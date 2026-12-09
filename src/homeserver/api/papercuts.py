"""Papercuts: one-tap "this annoyed me" notes stored with the context they were logged in.

POST needs the additive write scope; listing and dismissing need admin (see core.auth).
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Papercut, Repository

router = APIRouter(prefix="/papercuts")

MAX_TEXT = 500
MAX_EVENTS = 20


class PapercutEvent(BaseModel):
    """One recent UI event as the web app saw it (kept as sent, only bounded)."""

    model_config = ConfigDict(extra="forbid")

    card: str = Field(max_length=40)
    kind: str = Field(max_length=20)
    at: str = Field(max_length=40)


class PapercutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=MAX_TEXT)
    screen: str | None = Field(default=None, max_length=40)
    card: str | None = Field(default=None, max_length=40)
    device_kind: str | None = Field(default=None, max_length=20)
    build_version: str | None = Field(default=None, max_length=64)
    events: list[PapercutEvent] = Field(default_factory=list, max_length=MAX_EVENTS)


class PapercutOut(BaseModel):
    id: int
    text: str | None
    screen: str | None
    card: str | None
    device_kind: str | None
    build_version: str | None
    events: list[dict[str, Any]]
    created_at: datetime
    dismissed_at: datetime | None

    @classmethod
    def from_papercut(cls, p: Papercut) -> "PapercutOut":
        return cls(**vars(p))


def log_papercut(repo: Repository, body: PapercutIn, at: datetime) -> Papercut:
    """Store a papercut; blank text is stored as none (an empty note is fine)."""
    text = (body.text or "").strip() or None
    return repo.add_papercut(
        text,
        body.screen,
        body.card,
        body.device_kind,
        body.build_version,
        [e.model_dump() for e in body.events],
        at,
    )


@router.post("", status_code=201)
def add_papercut(
    body: PapercutIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> PapercutOut:
    clock: Clock = request.app.state.clock
    papercut = log_papercut(repo, body, clock.now())
    repo.session.commit()
    return PapercutOut.from_papercut(papercut)


@router.get("")
def list_papercuts(repo: Annotated[Repository, Depends(get_repo)]) -> list[PapercutOut]:
    """Undismissed papercuts, oldest first."""
    return [PapercutOut.from_papercut(p) for p in repo.list_papercuts()]


@router.post("/{papercut_id}/dismiss", status_code=204)
def dismiss_papercut(
    papercut_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    clock: Clock = request.app.state.clock
    if not repo.dismiss_papercut(papercut_id, clock.now()):
        raise HTTPException(status_code=404, detail="unknown or already dismissed papercut")
    repo.session.commit()
    return Response(status_code=204)
