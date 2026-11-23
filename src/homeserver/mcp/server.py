import asyncio
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from homeserver.api.weather import CurrentWeather
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_current_weather
from homeserver.store.repo import Repository

READ_ONLY = ToolAnnotations(readOnlyHint=True)


@dataclass(frozen=True)
class McpDeps:
    settings: Settings
    clock: Clock
    source_names: Callable[[], list[str]]
    open_repo: Callable[[], AbstractContextManager[Repository]]


def build_mcp(deps: McpDeps) -> FastMCP:
    """Read-only MCP tools over the same query layer the REST API uses."""
    # DNS-rebinding protection: only the configured hostnames (any port) may be used as Host.
    # The bare name covers a Host header without a port, "name:*" any port.
    allowed = [
        entry
        for h in deps.settings.allowed_host_list
        for entry in ((h,) if ":" in h else (h, f"{h}:*"))
    ]
    mcp = FastMCP(
        "homeserver",
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=allowed
        ),
    )

    @mcp.tool(annotations=READ_ONLY)
    async def get_weather() -> dict[str, Any]:
        """Current weather at home, with the observation time (as_of) and a stale flag."""

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("weather")
                error = status.last_error if status else None
                return get_current_weather(repo, deps.settings, deps.clock), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no weather data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        body = CurrentWeather(
            temperature_c=result.temperature_c,
            wind_kmh=result.wind_kmh,
            weather_code=result.weather_code,
            as_of=result.as_of,
            stale=result.stale,
        )
        data = body.model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def source_status() -> list[dict[str, Any]]:
        """Per data source: last successful fetch and last error, if any."""

        def load() -> list[dict[str, Any]]:
            entries: list[dict[str, Any]] = []
            with deps.open_repo() as repo:
                for name in deps.source_names():
                    status = repo.get_status(name)
                    entries.append(
                        {
                            "source": name,
                            "last_success": status.last_success.astimezone(UTC).strftime(
                                "%Y-%m-%dT%H:%M:%SZ"
                            )
                            if status and status.last_success
                            else None,
                            "last_error": status.last_error if status else None,
                        }
                    )
            return entries

        return await asyncio.to_thread(load)

    return mcp
