"""Archive the page behind a captured link, once, in the background.

The outcome (saved, blocked, gone or failed) is stored on the capture row. A failure is only
recorded: nothing retries it. Files go under `<archive_dir>/captures/<capture id>.*`, apart from
the Instapaper archive so the two id spaces cannot collide.
"""

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.instapaper.archive import FAILED, archive_bookmark, new_client
from homeserver.store.db import OpenRepo

log = logging.getLogger(__name__)

CaptureArchiver = Callable[[int, str], Awaitable[None]]


def make_capture_archiver(settings: Settings, open_repo: OpenRepo, clock: Clock) -> CaptureArchiver:
    archive_dir = Path(settings.archive_dir) / "captures"

    async def archive(capture_id: int, url: str) -> None:
        try:
            async with new_client() as client:
                result = await archive_bookmark(client, capture_id, url, archive_dir, now=clock.now)
            status, path, error = result.status, result.path, result.error
        except Exception as exc:
            log.warning("capture %s archive failed: %s", capture_id, type(exc).__name__)
            status, path, error = FAILED, None, f"{type(exc).__name__}: {exc}"[:300]
        with open_repo() as repo:
            repo.set_capture_archive(capture_id, status, path, error)
            repo.session.commit()

    return archive
