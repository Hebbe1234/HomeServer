"""Line probes: TCP connect, DNS lookup and HTTPS HEAD timings. No ICMP (not available in the
container). A probe never raises: a timeout or error is a failed result, which is data."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

TIMEOUT_SECONDS = 3.0

Connect = Callable[[str, int], Awaitable[tuple[Any, Any]]]
Resolve = Callable[[str], Awaitable[object]]


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    latency_ms: float | None  # None when the probe failed


FAILED = ProbeResult(False, None)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


async def probe_tcp(
    host: str,
    port: int,
    connect: Connect = asyncio.open_connection,
    timeout_s: float = TIMEOUT_SECONDS,
) -> ProbeResult:
    started = time.perf_counter()
    try:
        _, writer = await asyncio.wait_for(connect(host, port), timeout_s)
    except (OSError, TimeoutError):
        return FAILED
    latency = _ms(started)
    try:
        writer.close()
        await writer.wait_closed()
    except OSError:
        pass
    return ProbeResult(True, latency)


async def _getaddrinfo(name: str) -> object:
    return await asyncio.get_running_loop().getaddrinfo(name, None)


async def probe_dns(
    name: str, resolve: Resolve = _getaddrinfo, timeout_s: float = TIMEOUT_SECONDS
) -> ProbeResult:
    started = time.perf_counter()
    try:
        await asyncio.wait_for(resolve(name), timeout_s)
    except (OSError, TimeoutError):
        return FAILED
    return ProbeResult(True, _ms(started))


async def probe_https(url: str, timeout_s: float = TIMEOUT_SECONDS) -> ProbeResult:
    """Connect plus HEAD; any answer below 500 counts as the line being up."""
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=False) as client:
            response = await client.head(url)
    except httpx.HTTPError:
        return FAILED
    if response.status_code >= 500:
        return FAILED
    return ProbeResult(True, _ms(started))


class Prober:
    def __init__(
        self,
        router_host: str,
        router_port: int,
        dns_name: str,
        https_url: str,
        connect: Connect = asyncio.open_connection,
        resolve: Resolve = _getaddrinfo,
    ) -> None:
        self._router = (router_host, router_port)
        self._dns_name = dns_name
        self._https_url = https_url
        self._connect = connect
        self._resolve = resolve

    async def probe_router(self) -> ProbeResult:
        return await probe_tcp(*self._router, connect=self._connect)

    async def probe_dns(self) -> ProbeResult:
        return await probe_dns(self._dns_name, resolve=self._resolve)

    async def probe_https(self) -> ProbeResult:
        return await probe_https(self._https_url)
