from datetime import date
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.podcast import DAY_RE, build_feed, list_episodes

router = APIRouter(prefix="/brief")


@router.get("/feed.xml")
def feed_xml(request: Request) -> Response:
    """The podcast feed; the middleware lets a feed:read token (?token=) or a full credential in."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    token = request.query_params.get("token", "")
    xml = build_feed(
        list_episodes(Path(settings.spoken_brief_dir)),
        base_url=str(request.base_url),
        token=token,
        built_at=clock.now(),
    )
    return Response(
        content=xml,
        media_type="application/rss+xml",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/audio/{day}.mp3")
def audio(request: Request, day: str) -> FileResponse:
    """One stored MP3 (range requests supported, so podcast apps can seek and resume)."""
    settings: Settings = request.app.state.settings
    if not DAY_RE.match(day):
        raise HTTPException(status_code=404, detail="no such episode")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=404, detail="no such episode") from None
    path = Path(settings.spoken_brief_dir) / f"{day}.mp3"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no such episode")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
