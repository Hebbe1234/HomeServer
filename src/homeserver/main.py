from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from homeserver.api.sources import router as sources_router
from homeserver.api.weather import router as weather_router
from homeserver.core.clock import Clock, SystemClock
from homeserver.core.config import Settings, get_settings
from homeserver.core.health import router as health_router
from homeserver.core.logging import configure_logging
from homeserver.core.scheduler import build_scheduler
from homeserver.mcp.server import McpDeps, build_mcp
from homeserver.sources.base import SourceRegistry
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.db import make_engine
from homeserver.store.repo import Repository


class _BareMcpPath:
    """ASGI app serving the MCP app for exactly /mcp (no trailing slash), without a redirect."""

    def __init__(self, mcp_app: ASGIApp) -> None:
        self._mcp_app = mcp_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        inner = dict(scope, path="/", root_path=scope.get("root_path", "") + "/mcp")
        await self._mcp_app(inner, receive, send)


def default_registry(settings: Settings) -> SourceRegistry:
    registry = SourceRegistry()
    registry.register(
        WeatherSource(
            settings.home_lat,
            settings.home_lon,
            settings.weather_interval_minutes,
            settings.weather_max_age_minutes,
        )
    )
    return registry


def create_app(
    settings: Settings | None = None,
    registry: SourceRegistry | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    configure_logging(resolved.log_level)
    engine = make_engine(resolved.database_url)
    sources = registry if registry is not None else default_registry(resolved)
    app_clock: Clock = clock if clock is not None else SystemClock()

    @contextmanager
    def default_open_repo() -> Iterator[Repository]:
        with Session(engine) as session:
            yield Repository(session)

    mcp = build_mcp(
        McpDeps(
            settings=resolved,
            clock=app_clock,
            source_names=lambda: [s.name for s in sources.all()],
            # Looked up on app.state at call time so tests can substitute it.
            open_repo=lambda: app.state.open_repo(),
        )
    )
    # Must be created before the lifespan runs: it creates mcp.session_manager.
    mcp_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        scheduler = build_scheduler(sources, sessionmaker(engine), app_clock)
        scheduler.start()
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            scheduler.shutdown(wait=False)
            engine.dispose()

    app = FastAPI(title="HomeServer", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=resolved.allowed_host_list)
    app.state.settings = resolved
    app.state.engine = engine
    app.state.clock = app_clock
    app.state.registry = sources
    app.state.open_repo = default_open_repo
    app.state.mcp = mcp
    app.include_router(health_router)
    app.include_router(weather_router)
    app.include_router(sources_router)
    # Mounted under /mcp (the SDK serves its endpoint at "/" of the sub-app) so every other path
    # keeps FastAPI's JSON 404 and trailing-slash redirects. A bare /mcp (what clients are
    # configured with) is served directly: a Mount alone would answer it with a redirect.
    app.router.routes.append(Route("/mcp", endpoint=_BareMcpPath(mcp_app)))
    app.mount("/mcp", mcp_app)
    return app
