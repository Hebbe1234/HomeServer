"""`GET /tap/{tag}?t=<token>`: the URL an NFC tag opens (#1464); the token is the credential."""

import html
from collections.abc import Iterator
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from homeserver.core.clock import Clock
from homeserver.store.repo import Repository
from homeserver.tap import TapRepo, TapTag

router = APIRouter(prefix="/tap")


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Not found")


def _page(body: str) -> HTMLResponse:
    doc = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Tap</title></head>"
        '<body style="font-family:system-ui,sans-serif;font-size:1.4rem;padding:2rem;'
        f'text-align:center">{body}</body></html>'
    )
    return HTMLResponse(
        doc, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    )


def _authorized(repo: Repository, tag: int, t: str) -> tuple[TapRepo, TapTag]:
    taps = TapRepo(repo.session)
    found = taps.authorize(tag, t)
    if found is None:
        raise _not_found()
    return taps, found


@router.get("/{tag}", response_class=HTMLResponse)
def tap(
    tag: int,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    t: Annotated[str, Query(max_length=200)] = "",
) -> HTMLResponse:
    taps, found = _authorized(repo, tag, t)
    clock: Clock = request.app.state.clock
    event, _created = taps.tap(found, clock.now())
    repo.session.commit()
    undo = f"/tap/{found.id}/undo?t={t}&amp;e={event.id}"
    label = html.escape(found.label)
    if found.action_kind == "timer" and event.due_at is not None:
        tz = ZoneInfo(request.app.state.settings.timezone)
        ends = event.due_at.astimezone(tz)
        line = f"<p>Timer: {label}</p><p>ends {ends:%H:%M}</p>"
    else:
        verb = "Logged" if found.action_kind == "log" else "Done"
        line = f"<p>{verb}: {label}</p>"
    return _page(f'{line}<p><a href="{undo}">Undo</a></p>')


@router.get("/{tag}/undo", response_class=HTMLResponse)
def undo(
    tag: int,
    e: int,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    t: Annotated[str, Query(max_length=200)] = "",
) -> HTMLResponse:
    taps, found = _authorized(repo, tag, t)
    clock: Clock = request.app.state.clock
    if not taps.undo(found, e, clock.now()):
        raise _not_found()
    repo.session.commit()
    return _page(f"<p>Undone: {html.escape(found.label)}</p>")
