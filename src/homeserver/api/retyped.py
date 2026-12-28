"""Retyped admin API (#1080): the repeated-instruction candidates and Accept, Edit, Dismiss.

Admin scope (see core.auth). All routes answer 404 while HOMESERVER_RETYPED_ENABLED is off.
Accept never writes files or issues: it marks the pattern accepted and returns the draft line.
Dismissed patterns vanish from the list for good. Every write is audited (no quote text).
"""

from dataclasses import replace
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository, RetypedPattern

router = APIRouter(prefix="/admin/retyped")
ACTOR = "admin"
MAX_DRAFT = 500


class PatternOut(BaseModel):
    id: int
    count: int
    first_seen: datetime
    last_seen: datetime
    quotes: list[str]
    status: str
    draft_text: str | None

    @classmethod
    def of(cls, p: RetypedPattern) -> "PatternOut":
        return cls(
            id=p.id,
            count=p.count,
            first_seen=p.first_seen,
            last_seen=p.last_seen,
            quotes=p.quotes,
            status=p.status,
            draft_text=p.draft_text,
        )


class ScanOut(BaseModel):
    scanned_at: datetime | None


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_text: str = Field(min_length=1, max_length=MAX_DRAFT)


class DraftOut(BaseModel):
    draft_text: str


def _enabled(request: Request) -> None:
    settings: Settings = request.app.state.settings
    if not settings.retyped_enabled:
        raise HTTPException(status_code=404, detail="Not Found")


Repo = Annotated[Repository, Depends(get_repo)]
Enabled = Depends(_enabled)


def _pattern(repo: Repository, pattern_id: int) -> RetypedPattern:
    p = repo.get_retyped(pattern_id)
    if p is None or p.status == "dismissed":
        raise HTTPException(status_code=404, detail="no such pattern")
    return p


def _audit(repo: Repository, clock: Clock, action: str, pattern_id: int) -> None:
    repo.add_audit(
        at=clock.now(),
        actor=ACTOR,
        action=action,
        issue_number=0,
        previous_labels=[f"retyped:{pattern_id}"],
    )


@router.get("", dependencies=[Enabled])
def list_patterns(repo: Repo) -> list[PatternOut]:
    return [PatternOut.of(p) for p in repo.list_retyped() if p.status != "dismissed"]


@router.get("/scan", dependencies=[Enabled])
def last_scan(repo: Repo) -> ScanOut:
    return ScanOut(scanned_at=repo.last_retyped_scan())


@router.post("/{pattern_id}/accept", dependencies=[Enabled])
def accept(pattern_id: int, request: Request, repo: Repo) -> DraftOut:
    p = _pattern(repo, pattern_id)
    clock: Clock = request.app.state.clock
    repo.set_retyped_status(pattern_id, "accepted", clock.now())
    _audit(repo, clock, "retyped_accept", pattern_id)
    repo.session.commit()
    return DraftOut(draft_text=p.draft_text or (p.quotes[0] if p.quotes else ""))


@router.post("/{pattern_id}/edit", dependencies=[Enabled])
def edit(pattern_id: int, body: DraftIn, request: Request, repo: Repo) -> PatternOut:
    p = _pattern(repo, pattern_id)
    clock: Clock = request.app.state.clock
    draft = body.draft_text.strip()
    repo.set_retyped_draft(pattern_id, draft, clock.now())
    _audit(repo, clock, "retyped_edit", pattern_id)
    repo.session.commit()
    return PatternOut.of(replace(p, draft_text=draft))


@router.post("/{pattern_id}/dismiss", status_code=204, dependencies=[Enabled])
def dismiss(pattern_id: int, request: Request, repo: Repo) -> None:
    _pattern(repo, pattern_id)
    clock: Clock = request.app.state.clock
    repo.set_retyped_status(pattern_id, "dismissed", clock.now())
    _audit(repo, clock, "retyped_dismiss", pattern_id)
    repo.session.commit()
