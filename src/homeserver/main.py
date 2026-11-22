from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from homeserver.api.weather import router as weather_router
from homeserver.core.clock import Clock, SystemClock
from homeserver.core.config import Settings, get_settings
from homeserver.core.health import router as health_router
from homeserver.core.scheduler import build_scheduler
from homeserver.sources.base import SourceRegistry
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.db import make_engine


def default_registry(settings: Settings) -> SourceRegistry:
    registry = SourceRegistry()
    registry.register(
        WeatherSource(settings.home_lat, settings.home_lon, settings.weather_interval_minutes)
    )
    return registry


def create_app(
    settings: Settings | None = None,
    registry: SourceRegistry | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    engine = make_engine(resolved.database_url)
    sources = registry if registry is not None else default_registry(resolved)
    app_clock: Clock = clock if clock is not None else SystemClock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        scheduler = build_scheduler(sources, sessionmaker(engine), app_clock)
        scheduler.start()
        try:
            yield
        finally:
            scheduler.shutdown(wait=False)
            engine.dispose()

    app = FastAPI(title="HomeServer", lifespan=lifespan)
    app.state.settings = resolved
    app.state.engine = engine
    app.state.clock = app_clock
    app.include_router(health_router)
    app.include_router(weather_router)
    return app
