from fastapi import FastAPI

from homeserver.core.config import Settings, get_settings
from homeserver.core.health import router as health_router


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="HomeServer")
    app.state.settings = settings if settings is not None else get_settings()
    app.include_router(health_router)
    return app
