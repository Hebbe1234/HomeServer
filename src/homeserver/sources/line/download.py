"""Optional nightly download test: fetch one fixed small file (5-10 MB) and store the seconds and
Mbit/s as a `download` record, one per local day. Off unless `line_download_url` is set. A failed
download is data too (`ok=false`), never a job error."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import httpx

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.sources.line.source import SOURCE
from homeserver.store.db import OpenRepo

logger = logging.getLogger(__name__)

KIND_DOWNLOAD = "download"
TIMEOUT_SECONDS = 120.0
MAX_BYTES = 50_000_000  # stop reading beyond this: the file is meant to be 5-10 MB

Monotonic = Callable[[], float]


@dataclass(frozen=True)
class DownloadResult:
    ok: bool
    seconds: float | None
    bytes: int
    mbit_per_s: float | None


FAILED = DownloadResult(False, None, 0, None)


async def measure_download(
    url: str,
    client: httpx.AsyncClient | None = None,
    monotonic: Monotonic = time.perf_counter,
    timeout_s: float = TIMEOUT_SECONDS,
) -> DownloadResult:
    """Time a full GET of `url`. Any error, a status of 400 or more or an empty body fails."""
    own = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=True)
    started = monotonic()
    received = 0
    try:
        async with http.stream("GET", url) as response:
            if response.status_code >= 400:
                return FAILED
            async for chunk in response.aiter_bytes():
                received += len(chunk)
                if received >= MAX_BYTES:
                    break
    except httpx.HTTPError:
        return FAILED
    finally:
        if own:
            await http.aclose()
    seconds = monotonic() - started
    if received == 0 or seconds <= 0:
        return FAILED
    return DownloadResult(
        True, round(seconds, 3), received, round(received * 8 / 1_000_000 / seconds, 2)
    )


def download_record(result: DownloadResult, clock: Clock, tz_name: str) -> Record:
    now = clock.now()
    day = now.astimezone(ZoneInfo(tz_name)).date().isoformat()
    payload = {
        "ok": result.ok,
        "seconds": result.seconds,
        "bytes": result.bytes,
        "mbit_per_s": result.mbit_per_s,
    }
    return Record(SOURCE, KIND_DOWNLOAD, day, payload, now)


def make_line_download_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        url = settings.line_download_url
        if not url:
            return
        try:
            result = await measure_download(url)
            record = download_record(result, clock, settings.timezone)

            def save() -> None:
                with open_repo() as repo:
                    repo.upsert_record(record)
                    repo.session.commit()

            await asyncio.to_thread(save)
        except Exception:
            logger.exception("line download test failed")

    return job
