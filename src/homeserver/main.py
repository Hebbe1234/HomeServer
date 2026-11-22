from fastapi import FastAPI

from homeserver.core.config import Settings, get_settings
from homeserver.core.health import router as health_router
from homeserver.store.db import make_engine


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="HomeServer")
    app.state.settings = settings if settings is not None else get_settings()
    app.state.engine = make_engine(app.state.settings.database_url)
    app.include_router(health_router)
    return app
