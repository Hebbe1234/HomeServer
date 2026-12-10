"""Line quality source: every run probes the router, a public DNS name and an HTTPS endpoint and
stores one `probe` record per target. A failing probe is data (`ok=false`), never a source error."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Protocol

from homeserver.sources.base import Record
from homeserver.sources.line.probe import FAILED, ProbeResult

SOURCE = "line"
KIND_PROBE = "probe"
TARGETS = ("router", "dns", "https")

logger = logging.getLogger(__name__)


class ProberApi(Protocol):
    async def probe_router(self) -> ProbeResult: ...
    async def probe_dns(self) -> ProbeResult: ...
    async def probe_https(self) -> ProbeResult: ...


class LineSource:
    name = SOURCE

    def __init__(
        self,
        prober: ProberApi,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._prober = prober
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    async def _safe(self, target: str, probe: Callable[[], Awaitable[ProbeResult]]) -> ProbeResult:
        try:
            return await probe()
        except Exception:
            logger.exception("line probe %s crashed", target)
            return FAILED

    async def fetch(self) -> list[Record]:
        at = self._now()
        probes = {
            "router": self._prober.probe_router,
            "dns": self._prober.probe_dns,
            "https": self._prober.probe_https,
        }
        results = await asyncio.gather(*(self._safe(t, p) for t, p in probes.items()))
        stamp = at.isoformat()
        return [
            Record(
                SOURCE,
                KIND_PROBE,
                f"{target}@{stamp}",
                {"target": target, "ok": r.ok, "latency_ms": r.latency_ms, "at": stamp},
                at,
            )
            for target, r in zip(probes, results, strict=True)
        ]
