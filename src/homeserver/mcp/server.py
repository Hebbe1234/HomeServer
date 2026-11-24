import asyncio
import datetime
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from starlette.applications import Starlette

from homeserver.api.brief import build_brief
from homeserver.api.commute import Commute
from homeserver.api.events import EventList, EventOut
from homeserver.api.films import Films
from homeserver.api.library import LibraryStatus
from homeserver.api.prices import Prices
from homeserver.api.server_health import ServerHealth
from homeserver.api.sources import SourceStatusOut
from homeserver.api.tasks import DayHistory, TaskList, TaskOut
from homeserver.api.today import Today
from homeserver.api.weather import CurrentWeather
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import (
    get_commute,
    get_completion_history,
    get_current_weather,
    get_day,
    get_films,
    get_library,
    get_prices,
    get_server_health,
    get_source_statuses,
    get_tasks,
    list_events,
)
from homeserver.sources.base import Source
from homeserver.store.repo import Repository

READ_ONLY = ToolAnnotations(read_only_hint=True)


@dataclass(frozen=True)
class McpDeps:
    settings: Settings
    clock: Clock
    sources: Callable[[], list[Source]]
    open_repo: Callable[[], AbstractContextManager[Repository]]


def build_mcp(deps: McpDeps) -> MCPServer:
    """Read-only MCP tools over the same query layer the REST API uses."""
    mcp = MCPServer("homeserver")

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
        """Per data source: last success and attempt, last error, and whether its data is stale."""

        def load() -> list[dict[str, Any]]:
            with deps.open_repo() as repo:
                results = get_source_statuses(repo, deps.clock, deps.sources())
            return [SourceStatusOut.from_result(r).model_dump(mode="json") for r in results]

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def list_tasks() -> dict[str, Any]:
        """Active Todoist tasks (dated first, then urgent first), with as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_tasks(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no task data yet"}
        body = TaskList(
            tasks=[TaskOut(**vars(t)) for t in result.tasks],
            as_of=result.as_of,
            stale=result.stale,
        )
        return body.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_task_history(days: int = 30) -> dict[str, Any]:
        """Completed Todoist tasks per local day (newest first, today included) for the last
        `days` days (1-365, default 30): counts and per-project counts only, no task content."""
        if not 1 <= days <= 365:
            raise ValueError("days must be between 1 and 365")

        def load() -> list[Any] | None:
            with deps.open_repo() as repo:
                if repo.latest_record("todoist", "task_snapshot") is None:
                    return None
                return get_completion_history(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no task data yet"}
        return {"days": [DayHistory(**vars(d)).model_dump(mode="json") for d in result]}

    @mcp.tool(annotations=READ_ONLY)
    async def get_daily_brief() -> dict[str, Any]:
        """Today's brief: weather, events, tasks due, overdue count and library loans due soon,
        plus a ready-made `text` summary and `sections_missing` (sources without fresh data).
        Use it to write a friendly, concise morning summary for the user; mention missing
        sections only if relevant."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return build_brief(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        return result.model_dump(mode="json")  # type: ignore[no-any-return]

    @mcp.tool(annotations=READ_ONLY, name="get_library")
    async def library_status() -> dict[str, Any]:
        """Library loans (soonest due first) and reservations, with counts, as_of and stale."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_library(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no library data yet"}
        return LibraryStatus.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="list_events")
    async def list_calendar_events() -> dict[str, Any]:
        """Upcoming Google Calendar events (chronological), with as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return list_events(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no event data yet"}
        body = EventList(
            events=[EventOut(**vars(e)) for e in result.events],
            as_of=result.as_of,
            stale=result.stale,
        )
        return body.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_electricity_prices(date: str | None = None, window: int = 3) -> dict[str, Any]:
        """Hourly Danish spot prices (DKK per kWh) for one day (ISO date, default today at home):
        the current hour, cheapest and most expensive hour, and the cheapest `window` consecutive
        hours (1-6, default 3), with as_of and a stale flag."""
        if not 1 <= window <= 6:
            raise ValueError("window must be between 1 and 6")
        day = datetime.date.fromisoformat(date) if date else None

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("electricity")
                error = status.last_error if status else None
                return get_prices(repo, deps.settings, deps.clock, day, window), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no price data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        data = Prices.from_result(result).model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def list_films(days: int = 90) -> dict[str, Any]:
        """Films logged on Letterboxd in the last `days` days (1-3650, default 90), newest first
        (title, year, rating, rewatch, watched date), the number of films per month of the current
        year, and the average rating (unrated ignored), with as_of and a stale flag."""
        if not 1 <= days <= 3650:
            raise ValueError("days must be between 1 and 3650")

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("letterboxd")
                error = status.last_error if status else None
                return get_films(repo, deps.settings, deps.clock, days), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no film data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        data = Films.from_result(result).model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY, name="get_commute")
    async def get_commute_tool(days: int = 14) -> dict[str, Any]:
        """Drive times between home and work from the last `days` days (1-90, default 14), per
        direction (home_to_work, work_to_home): the latest sample, the typical (median) travel
        seconds per weekday (0 = Monday) and hour of day, and the slowest sample, with as_of and
        a stale flag."""
        if not 1 <= days <= 90:
            raise ValueError("days must be between 1 and 90")

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("commute")
                error = status.last_error if status else None
                return get_commute(repo, deps.settings, deps.clock, days), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no commute data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        data = Commute.from_result(result).model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def get_server_health_status() -> dict[str, Any]:
        """Health of the home server and the hub: overall status (ok, warn, critical), a list of
        problems (disk nearly full, old backup, low memory, stale metrics or sources), the latest
        host metrics, and as_of with a stale flag. Never unavailable: no data yet is a warn."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_server_health(repo, deps.settings, deps.clock, deps.sources())

        result = await asyncio.to_thread(load)
        return ServerHealth.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_today(date: str | None = None) -> dict[str, Any]:
        """One day (ISO date, default today at home) as a merged timeline of calendar events and
        tasks in time order: overdue tasks, all-day events, timed items, then tasks without a
        time. Also tomorrow's first items, today's weather, and per-source freshness."""
        day = datetime.date.fromisoformat(date) if date else None

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_day(repo, deps.settings, deps.clock, day)

        result = await asyncio.to_thread(load)
        return Today.from_result(result).model_dump(mode="json")

    return mcp


def build_mcp_app(mcp: MCPServer, settings: Settings) -> Starlette:
    """Streamable-HTTP ASGI app serving the endpoint at "/" of the sub-app it is mounted as."""
    # DNS-rebinding protection: only the configured hostnames (any port) may be used as Host.
    # The bare name covers a Host header without a port, "name:*" any port.
    allowed = [
        entry for h in settings.allowed_host_list for entry in ((h,) if ":" in h else (h, f"{h}:*"))
    ]
    return mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=allowed
        ),
    )
