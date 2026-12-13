"""Tap tag admin (#1465): list, create, enable/disable and rotate NFC tags.

Guarded by the admin token alone (404 when it is unset, 401 when wrong). A token is returned
once, in the response that creates or rotates it.
"""

import hmac
from collections.abc import Iterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from homeserver.store.repo import Repository
from homeserver.tap import TapError, TapRepo, TapTag


def admin_guard(request: Request, x_admin_token: Annotated[str | None, Header()] = None) -> None:
    configured = request.app.state.settings.admin_token
    if configured is None:
        raise HTTPException(status_code=404, detail="Not Found")
    expected = configured.get_secret_value().encode()
    if not hmac.compare_digest((x_admin_token or "").encode(), expected):
        raise HTTPException(status_code=401, detail="Invalid or missing admin token")


router = APIRouter(prefix="/admin/tap", dependencies=[Depends(admin_guard)])


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


Repo = Annotated[Repository, Depends(get_repo)]


class TagOut(BaseModel):
    id: int
    label: str
    action: Literal["log", "ack", "timer"]
    ack_key: str | None
    timer_minutes: int | None
    enabled: bool


class TagsOut(BaseModel):
    tags: list[TagOut]


class TagCreateIn(BaseModel):
    label: str
    action: Literal["log", "ack", "timer"] = "log"
    ack_key: str | None = None
    timer_minutes: int | None = None


class CreatedTagOut(BaseModel):
    tag: TagOut
    token: str
    path: str


class RotatedOut(BaseModel):
    id: int
    token: str
    path: str


class EnabledIn(BaseModel):
    enabled: bool


def _out(t: TapTag) -> TagOut:
    return TagOut(
        id=t.id,
        label=t.label,
        action=t.action_kind,  # type: ignore[arg-type]
        ack_key=t.ack_key,
        timer_minutes=t.timer_minutes,
        enabled=t.enabled,
    )


def _path(tag_id: int, token: str) -> str:
    return f"/tap/{tag_id}?t={token}"


@router.get("/tags", response_model=TagsOut)
def list_tags(repo: Repo) -> TagsOut:
    return TagsOut(tags=[_out(t) for t in TapRepo(repo.session).list_tags()])


@router.post("/tags", response_model=CreatedTagOut, status_code=201)
def create_tag(body: TagCreateIn, repo: Repo) -> CreatedTagOut:
    try:
        tag, token = TapRepo(repo.session).create_tag(
            body.label, body.action, body.ack_key, body.timer_minutes
        )
    except TapError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return CreatedTagOut(tag=_out(tag), token=token, path=_path(tag.id, token))


@router.post("/tags/{tag_id}/enabled", response_model=TagOut)
def set_enabled(tag_id: int, body: EnabledIn, repo: Repo) -> TagOut:
    taps = TapRepo(repo.session)
    if not taps.set_enabled(tag_id, body.enabled):
        raise HTTPException(status_code=404, detail="Unknown tag")
    repo.session.commit()
    return _out(next(t for t in taps.list_tags() if t.id == tag_id))


@router.post("/tags/{tag_id}/rotate", response_model=RotatedOut)
def rotate(tag_id: int, repo: Repo) -> RotatedOut:
    token = TapRepo(repo.session).rotate(tag_id)
    if token is None:
        raise HTTPException(status_code=404, detail="Unknown tag")
    repo.session.commit()
    return RotatedOut(id=tag_id, token=token, path=_path(tag_id, token))
