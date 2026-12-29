"""Obsidian notes: the indexed list, one note with its links and backlinks, and the tags.

The `note` table holds metadata only; a note's text is read from the vault when asked for and
parsed again, so a note that turned private (or vanished) since the last scan answers 404 and
never shows up as a backlink. Private notes are not in the table in the first place.
"""

from collections import Counter
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.sources.obsidian.parser import Note, parse_note
from homeserver.store.repo import NoteMeta, Repository

router = APIRouter(prefix="/notes")


class NoteItem(BaseModel):
    path: str
    title: str
    tags: list[str]
    mtime: datetime


class TagCount(BaseModel):
    tag: str
    count: int


class NoteLink(BaseModel):
    target: str
    path: str | None  # the indexed note it points to, or None when none matches


class Backlink(BaseModel):
    path: str
    title: str


class NoteOut(BaseModel):
    path: str
    title: str
    tags: list[str]
    mtime: datetime
    text: str
    links: list[NoteLink]
    backlinks: list[Backlink]


def _bare(value: str) -> str:
    value = value.strip().lower()
    return value.removesuffix(".md")


class LinkResolver:
    """Resolves a wikilink target to an indexed note path: full path first, then file name."""

    def __init__(self, notes: list[NoteMeta]) -> None:
        self._by_path: dict[str, str] = {}
        self._by_stem: dict[str, str] = {}
        for n in sorted(notes, key=lambda n: n.path):
            self._by_path.setdefault(_bare(n.path), n.path)
            self._by_stem.setdefault(PurePosixPath(n.path).stem.lower(), n.path)
        self._paths = list(self._by_path.items())

    def resolve(self, target: str) -> str | None:
        key = _bare(target)
        if key in self._by_path:
            return self._by_path[key]
        if "/" not in key:
            return self._by_stem.get(key)
        for bare, path in self._paths:
            if bare.endswith("/" + key):
                return path
        return None


def _read_public(vault: Path, path: str) -> Note | None:
    """The note re-read from the vault; None when missing, unreadable, outside it or private."""
    try:
        root = vault.resolve()
        file = (root / path).resolve()
        file.relative_to(root)
        if not file.is_file():
            return None
        raw = file.read_bytes()
        mtime = file.stat().st_mtime
    except (OSError, ValueError):
        return None
    note = parse_note(path, raw, mtime)
    return None if note.private else note


def _vault(request: Request) -> Path | None:
    settings: Settings = request.app.state.settings
    return Path(settings.obsidian_dir) if settings.obsidian_dir else None


@router.get("")
def list_notes(
    repo: Annotated[Repository, Depends(get_repo)],
    folder: str = "",
    tag: str = "",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[NoteItem]:
    """Indexed notes, newest first, without their text."""
    prefix = folder.strip().strip("/")
    wanted = tag.strip().lstrip("#")
    items: list[NoteItem] = []
    for n in repo.list_note_meta():
        if prefix and not n.path.startswith(prefix + "/"):
            continue
        if wanted and wanted not in n.tags:
            continue
        items.append(NoteItem(path=n.path, title=n.title, tags=n.tags, mtime=n.mtime))
        if len(items) >= limit:
            break
    return items


@router.get("/tags")
def list_tags(repo: Annotated[Repository, Depends(get_repo)]) -> list[TagCount]:
    counts = Counter(t for n in repo.list_note_meta() for t in n.tags)
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [TagCount(tag=t, count=c) for t, c in ordered]


@router.get("/{path:path}")
def get_note(
    path: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> NoteOut:
    notes = repo.list_note_meta()
    meta = next((n for n in notes if n.path == path), None)
    vault = _vault(request)
    note = _read_public(vault, path) if meta is not None and vault is not None else None
    if meta is None or note is None or vault is None:
        raise HTTPException(status_code=404, detail="unknown note")
    resolver = LinkResolver(notes)
    links = [NoteLink(target=t, path=resolver.resolve(t)) for t in meta.links]
    backlinks: list[Backlink] = []
    for other in notes:
        if other.path == path:
            continue
        points_here = any(resolver.resolve(t) == path for t in other.links)
        if points_here and _read_public(vault, other.path) is not None:
            backlinks.append(Backlink(path=other.path, title=other.title))
    return NoteOut(
        path=meta.path,
        title=meta.title,
        tags=meta.tags,
        mtime=meta.mtime,
        text=note.text,
        links=links,
        backlinks=sorted(backlinks, key=lambda b: b.path),
    )
