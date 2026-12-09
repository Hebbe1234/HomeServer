"""Weekly Retyped job (#1080): scan the owner's own typed prompts for repeated instructions.

Off unless HOMESERVER_RETYPED_ENABLED is true; with the flag off, or without a transcript
directory, nothing is read. Only fingerprints, counts and short quotes are stored.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.retyped import WINDOW_DAYS, find_patterns
from homeserver.sources.claude_usage.prompts import iter_user_prompts
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


def _prompts(root: Path, since: datetime) -> Iterator[tuple[datetime, str, str]]:
    for path in sorted(root.glob("*/*.jsonl")):
        try:
            if path.stat().st_mtime < since.timestamp():
                continue  # untouched since before the window: no prompt in it
        except OSError:
            continue
        yield from iter_user_prompts(path)


def scan(repo: Repository, settings: Settings, clock: Clock) -> int | None:
    """Run one scan; return the number of patterns found, or None when it did nothing."""
    if not settings.retyped_enabled or not settings.claude_usage_dir:
        return None
    root = Path(settings.claude_usage_dir)
    if not root.is_dir():
        return None
    now = clock.now()
    patterns = find_patterns(_prompts(root, now - timedelta(days=WINDOW_DAYS)), now)
    repo.upsert_retyped(patterns, now)
    repo.session.commit()
    return len(patterns)


def make_retyped_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            scan(repo, settings, clock)

    async def job() -> None:
        if not settings.retyped_enabled:
            return
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.error("retyped scan failed")

    return job
