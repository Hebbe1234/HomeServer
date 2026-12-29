"""The saved page arrangement: GET /ui/layout and the admin save and undo routes.

Each save adds a row that remembers the version it replaced; undo drops the newest row. No saved
row means the web app shows its built-in arrangement. Writes are not audited: the audit table
needs an issue number.
"""

import unicodedata
from collections.abc import Hashable, Iterable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from homeserver.api.films import get_repo
from homeserver.api.taste import admin_guard
from homeserver.core.clock import Clock
from homeserver.store.repo import Repository

router = APIRouter()

KEEP_VERSIONS = 50

Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9:_-]{0,59}$")]


def no_control_characters(value: str) -> str:
    """JSONB cannot store NUL, and no other control character belongs in a name either."""
    if any(unicodedata.category(c) == "Cc" for c in value):
        raise ValueError("control character")
    return value


Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=40),
    AfterValidator(no_control_characters),
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(Strict):
    id: Id
    label: Label
    button: bool
    custom: bool


class Placement(Strict):
    section: Id
    always: bool
    placed: bool


def unique(values: Iterable[Hashable]) -> bool:
    seen = list(values)
    return len(seen) == len(set(seen))


class Doc(Strict):
    pages: list[Page] = Field(max_length=60)
    areas: dict[Id, Annotated[list[Placement], Field(max_length=300)]] = Field(max_length=100)
    known: list[Id] = Field(max_length=1000)

    @model_validator(mode="after")
    def no_duplicates(self) -> "Doc":
        if not unique(p.id for p in self.pages):
            raise ValueError("duplicate page id")
        if not all(unique(p.section for p in area) for area in self.areas.values()):
            raise ValueError("a section appears twice in one area")
        return self


class SaveIn(Strict):
    base_version: int | None
    doc: Doc


class UndoIn(Strict):
    base_version: int


class LayoutOut(BaseModel):
    version: int | None
    doc: dict[str, Any] | None
    can_undo: bool


def current(repo: Repository) -> LayoutOut:
    row = repo.latest_ui_layout()
    if row is None:
        return LayoutOut(version=None, doc=None, can_undo=False)
    can_undo = row.base_version is None or repo.has_ui_layout(row.base_version)
    return LayoutOut(version=row.version, doc=row.doc, can_undo=can_undo)


def lock_at(repo: Repository, base_version: int | None) -> LayoutOut:
    """Lock the table and return the current state, or 409 if the caller has not seen it."""
    repo.lock_ui_layout()
    state = current(repo)
    if state.version != base_version:
        raise HTTPException(status_code=409, detail="The layout has changed; reload it")
    return state


@router.get("/ui/layout")
def get_layout(repo: Annotated[Repository, Depends(get_repo)]) -> LayoutOut:
    return current(repo)


@router.put("/admin/layout", dependencies=[Depends(admin_guard)])
def save_layout(
    body: SaveIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> LayoutOut:
    clock: Clock = request.app.state.clock
    lock_at(repo, body.base_version)
    repo.add_ui_layout(body.base_version, body.doc.model_dump(), clock.now())
    repo.prune_ui_layout(KEEP_VERSIONS)
    state = current(repo)
    repo.session.commit()
    return state


@router.post("/admin/layout/undo", dependencies=[Depends(admin_guard)])
def undo_layout(body: UndoIn, repo: Annotated[Repository, Depends(get_repo)]) -> LayoutOut:
    if not lock_at(repo, body.base_version).can_undo:
        raise HTTPException(status_code=409, detail="Nothing to undo")
    repo.delete_ui_layout(body.base_version)
    state = current(repo)
    repo.session.commit()
    return state
