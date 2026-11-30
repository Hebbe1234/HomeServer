"""Nightly spoken brief: speakable text, Piper synthesis (own virtualenv) and file rotation."""

import asyncio
import logging
import re
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.api.brief import build_brief
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.base import Record, error_text
from homeserver.speech import speakable_brief
from homeserver.store.db import OpenRepo

logger = logging.getLogger(__name__)

SOURCE = "spoken_brief"
SYNTH_TIMEOUT_SECONDS = 300
_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.mp3$")

KIND_RUN = "run"

Synth = Callable[[str, Path], Awaitable[None]]


def run_record(today: date, size: int, seconds: float, at: datetime) -> Record:
    """One successful run (size and run time) for the Hub data dashboard; one row per day."""
    payload = {"day": today.isoformat(), "bytes": size, "seconds": round(seconds, 1)}
    return Record(SOURCE, KIND_RUN, today.isoformat(), payload, at)


def rotate(out_dir: Path, keep: int) -> list[str]:
    """Delete all but the newest `keep` dated MP3 files; returns the names removed."""
    files = sorted(p.name for p in out_dir.iterdir() if _FILE_RE.match(p.name))
    stale = files[:-keep] if keep > 0 else files
    for name in stale:
        (out_dir / name).unlink()
    return stale


async def run_spoken_brief(
    *,
    build_text: Callable[[], str],
    synth: Synth,
    out_dir: Path,
    today: date,
    keep: int,
    mark_success: Callable[[int, float], None],
    mark_error: Callable[[str], None],
) -> bool:
    """One run. Never raises. Old files are only rotated after a new one was written."""
    tmp = out_dir / f".{today.isoformat()}.mp3.tmp"
    started = time.monotonic()
    try:
        text = await asyncio.to_thread(build_text)
        await asyncio.to_thread(out_dir.mkdir, parents=True, exist_ok=True)
        await synth(text, tmp)
        size = (await asyncio.to_thread(tmp.stat)).st_size
        if size == 0:
            raise RuntimeError("synthesis produced an empty file")
        await asyncio.to_thread(tmp.replace, out_dir / f"{today.isoformat()}.mp3")
        removed = await asyncio.to_thread(rotate, out_dir, keep)
        logger.info("spoken brief %s: %d bytes, %d rotated out", today, size, len(removed))
    except Exception as exc:
        logger.exception("spoken brief failed")
        await asyncio.to_thread(tmp.unlink, missing_ok=True)
        try:
            await asyncio.to_thread(mark_error, error_text(exc))
        except Exception:
            logger.exception("could not record spoken brief failure")
        return False
    try:
        await asyncio.to_thread(mark_success, size, time.monotonic() - started)
    except Exception:
        logger.exception("could not record spoken brief success")
    return True


def piper_synth(python: str, voice: str) -> Synth:
    """Synthesise in a subprocess of the Piper virtualenv, so the app stays light and isolated."""
    worker = Path(__file__).with_name("tts_worker.py")

    async def synth(text: str, out_path: Path) -> None:
        proc = await asyncio.create_subprocess_exec(
            python,
            str(worker),
            voice,
            str(out_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(text.encode()), SYNTH_TIMEOUT_SECONDS)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise RuntimeError(f"synthesis timed out after {SYNTH_TIMEOUT_SECONDS} s") from None
        if proc.returncode != 0:
            tail = err.decode(errors="replace").strip().splitlines()[-1:] or ["no output"]
            raise RuntimeError(f"synthesis exited with {proc.returncode}: {tail[0]}")

    return synth


def make_spoken_brief_runner(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    """The scheduler job: wires the real brief, Piper and the status row together."""

    def build_text() -> str:
        with open_repo() as repo:
            return speakable_brief(build_brief(repo, settings, clock))

    def mark_success(size: int, seconds: float) -> None:
        now = clock.now()
        today = now.astimezone(ZoneInfo(settings.timezone)).date()
        with open_repo() as repo:
            repo.upsert_record(run_record(today, size, seconds, now))
            repo.mark_success(SOURCE, now)
            repo.session.commit()

    def mark_error(message: str) -> None:
        with open_repo() as repo:
            repo.mark_error(SOURCE, clock.now(), message)
            repo.session.commit()

    synth = piper_synth(settings.piper_python or sys.executable, settings.piper_voice)

    async def job() -> None:
        today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
        await run_spoken_brief(
            build_text=build_text,
            synth=synth,
            out_dir=Path(settings.spoken_brief_dir),
            today=today,
            keep=settings.spoken_brief_keep,
            mark_success=mark_success,
            mark_error=mark_error,
        )

    return job
