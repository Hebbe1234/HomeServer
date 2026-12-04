from httpx import ASGITransport, AsyncClient

from homeserver.core.config import Settings
from homeserver.core.health import get_db_status, get_degraded_sources, is_unhealthy
from homeserver.main import create_app


async def test_health_returns_ok() -> None:
    settings = Settings(database_url="postgresql://u@h/db", home_lat=55.68, home_lon=12.57)
    app = create_app(settings)
    app.dependency_overrides[get_db_status] = lambda: "up"
    app.dependency_overrides[get_degraded_sources] = lambda: []
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "up", "sources": {"degraded": []}}
    assert app.state.settings is settings


async def _health(db: str, degraded: list[str]) -> tuple[int, dict[str, object]]:
    settings = Settings(database_url="postgresql://u@h/db", home_lat=55.68, home_lon=12.57)
    app = create_app(settings)
    app.dependency_overrides[get_db_status] = lambda: db
    app.dependency_overrides[get_degraded_sources] = lambda: degraded
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.get("/health")
    return response.status_code, response.json()


async def test_health_degraded_when_a_source_is_unhealthy() -> None:
    status, body = await _health("up", ["weather"])
    assert status == 200
    assert body == {"status": "degraded", "db": "up", "sources": {"degraded": ["weather"]}}


async def test_health_down_when_db_is_down() -> None:
    status, body = await _health("down", ["weather"])
    assert status == 503
    assert body == {"status": "down", "db": "down"}


def test_unconfigured_source_is_not_unhealthy() -> None:
    assert not is_unhealthy(False, "unconfigured")
    assert is_unhealthy(False, "boom")
    assert is_unhealthy(True, None)
    assert not is_unhealthy(False, None)
