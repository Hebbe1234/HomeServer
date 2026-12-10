import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.line.probe import (
    TIMEOUT_SECONDS,
    Prober,
    ProbeResult,
    probe_https,
    probe_tcp,
)
from homeserver.sources.line.source import LineSource

NOW = datetime(2026, 12, 10, 12, 0, 7, 123456, tzinfo=UTC)


class FakeWriter:
    def close(self) -> None:
        pass

    async def wait_closed(self) -> None:
        pass


async def test_tcp_probe_reports_latency() -> None:
    async def connect(host: str, port: int) -> tuple[Any, Any]:
        assert (host, port) == ("192.168.1.1", 80)
        return object(), FakeWriter()

    result = await probe_tcp("192.168.1.1", 80, connect=connect)
    assert result.ok and result.latency_ms is not None and result.latency_ms >= 0


async def test_tcp_probe_refused_is_a_failure_not_an_error() -> None:
    async def connect(host: str, port: int) -> tuple[Any, Any]:
        raise ConnectionRefusedError

    assert await probe_tcp("h", 80, connect=connect) == ProbeResult(False, None)


async def test_tcp_probe_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    async def connect(host: str, port: int) -> tuple[Any, Any]:
        await asyncio.sleep(10)
        return object(), FakeWriter()

    assert await probe_tcp("h", 80, connect=connect, timeout_s=0.01) == ProbeResult(False, None)
    assert TIMEOUT_SECONDS == 3.0


@respx.mock
async def test_https_probe_ok_and_failures() -> None:
    respx.head("https://example.test/").mock(return_value=httpx.Response(200))
    ok = await probe_https("https://example.test/")
    assert ok.ok and ok.latency_ms is not None
    respx.head("https://example.test/").mock(side_effect=httpx.ConnectTimeout("slow"))
    assert await probe_https("https://example.test/") == ProbeResult(False, None)
    respx.head("https://example.test/").mock(return_value=httpx.Response(503))
    assert (await probe_https("https://example.test/")).ok is False


async def test_prober_dns_ok_and_failure() -> None:
    async def resolve(name: str) -> object:
        assert name == "example.com"
        return [1]

    p = Prober("r", 80, "example.com", "https://x/", resolve=resolve)
    assert (await p.probe_dns()).ok

    async def broken(name: str) -> object:
        raise OSError("no dns")

    p = Prober("r", 80, "example.com", "https://x/", resolve=broken)
    assert await p.probe_dns() == ProbeResult(False, None)


class FakeProber:
    async def probe_router(self) -> ProbeResult:
        return ProbeResult(True, 1.5)

    async def probe_dns(self) -> ProbeResult:
        return ProbeResult(False, None)

    async def probe_https(self) -> ProbeResult:
        return ProbeResult(True, 40.25)


async def test_source_emits_one_probe_record_per_target() -> None:
    source = LineSource(FakeProber(), 1, 10, now=lambda: NOW)
    records = await source.fetch()
    assert source.name == "line" and len(records) == 3
    by_target = {r.payload["target"]: r for r in records}
    assert set(by_target) == {"router", "dns", "https"}
    assert all(r.kind == "probe" and r.observed_at == NOW for r in records)
    assert by_target["dns"].payload == {
        "target": "dns",
        "ok": False,
        "latency_ms": None,
        "at": NOW.isoformat(),
    }
    assert by_target["https"].payload["latency_ms"] == 40.25
    assert len({r.external_id for r in records}) == 3


async def test_source_never_raises_on_a_crashing_probe() -> None:
    class Crashing(FakeProber):
        async def probe_dns(self) -> ProbeResult:
            raise RuntimeError("boom")

    records = await LineSource(Crashing(), 1, 10, now=lambda: NOW).fetch()
    dns = next(r for r in records if r.payload["target"] == "dns")
    assert dns.payload["ok"] is False and dns.payload["latency_ms"] is None


def _names(**extra: object) -> list[str]:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )
    return [s.name for s in default_registry(settings).all()]


def test_registered_only_when_enabled_and_a_router_host_is_known() -> None:
    assert "line" not in _names()
    assert "line" not in _names(line_enabled=True)
    assert "line" in _names(line_enabled=True, line_router_host="192.168.1.1")
    assert "line" in _names(line_enabled=True, router_url="http://192.168.1.1/")
