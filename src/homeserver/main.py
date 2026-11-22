from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from homeserver.core.clock import SystemClock
from homeserver.core.config import Settings, get_settings
from homeserver.core.health import router as health_router
from homeserver.core.scheduler import build_scheduler
from homeserver.sources.base import SourceRegistry
from homeserver.store.db import make_engine


def create_app(settings: Settings | None = None, registry: SourceRegistry | None = None) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    engine = make_engine(resolved.database_url)
    sources = registry if registry is not None else SourceRegistry()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        scheduler = build_scheduler(sources, sessionmaker(engine), SystemClock())
        scheduler.start()
        try:
            yield
        finally:
            scheduler.shutdown(wait=False)
            engine.dispose()

    app = FastAPI(title="HomeServer", lifespan=lifespan)
    app.state.settings = resolved
    app.state.engine = engine
    app.include_router(health_router)
    return app
