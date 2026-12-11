from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ShelfTrimResult, get_shelf_trim
from homeserver.sources.arr.client import ArrFetchError, ArrService, delete_item
from homeserver.store.repo import Repository

router = APIRouter()

REMIND_DAYS = 30


class TrimCandidateOut(BaseModel):
    key: str
    title: str
    service: str
    size_gb: float
    score: int
    reason: str


class ShelfTrimOut(BaseModel):
    candidates: list[TrimCandidateOut]
    freed_gb: float
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: ShelfTrimResult) -> "ShelfTrimOut":
        return cls(
            candidates=[
                TrimCandidateOut(
                    key=c.key,
                    title=c.title,
                    service=c.service,
                    size_gb=round(c.size_bytes / 1024**3, 1),
                    score=c.score,
                    reason=c.reason,
                )
                for c in result.trim.candidates
            ],
            freed_gb=result.trim.freed_gb,
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/shelf-trim")
def shelf_trim(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ShelfTrimOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_shelf_trim(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no arr inventory yet")
    return ShelfTrimOut.from_result(result)


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["keep", "remove", "remind"]
    confirm: bool = False  # remove needs this to be true; nothing is deleted otherwise


class DecisionOut(BaseModel):
    key: str
    decision: str
    freed_gb: float | None = None
    until: datetime | None = None


def _service(settings: Settings, kind: str) -> ArrService | None:
    url, key = (
        (settings.sonarr_url, settings.sonarr_api_key)
        if kind == "sonarr"
        else (settings.radarr_url, settings.radarr_api_key)
    )
    return ArrService(kind, url, key.get_secret_value()) if url and key else None


@router.post("/shelf-trim/{key}/decision")
async def decide(
    key: str,
    body: DecisionIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> DecisionOut:
    """Keep hides a title for good, remind for 30 days; remove deletes it (and its files)
    through Radarr/Sonarr, only with `confirm`, and logs the freed space. A failed delete
    leaves nothing recorded."""
    clock: Clock = request.app.state.clock
    settings: Settings = request.app.state.settings
    record = next((r for r in repo.list_records("arr", "inventory") if r.external_id == key), None)
    if record is None:
        raise HTTPException(status_code=404, detail="no such title on the shelf")
    now = clock.now()
    title = record.payload["title"]
    if body.decision == "remove":
        if not body.confirm:
            raise HTTPException(status_code=400, detail="removing needs confirm=true")
        kind, _, item_id = key.partition(":")
        service = _service(settings, kind)
        if service is None or not item_id.isdigit():
            raise HTTPException(status_code=503, detail=f"{kind} is not configured")
        try:
            async with httpx.AsyncClient() as client:
                await delete_item(client, service, int(item_id))
        except ArrFetchError:
            raise HTTPException(status_code=502, detail=f"{kind} could not remove it") from None
        freed = int(record.payload.get("size_bytes") or 0)
        repo.add_shelf_decision(key, title, "remove", now, freed_bytes=freed)
        repo.session.commit()
        return DecisionOut(key=key, decision="remove", freed_gb=round(freed / 1024**3, 1))
    until = now + timedelta(days=REMIND_DAYS) if body.decision == "remind" else None
    repo.add_shelf_decision(key, title, body.decision, now, until=until)
    repo.session.commit()
    return DecisionOut(key=key, decision=body.decision, until=until)
