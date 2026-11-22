from httpx import ASGITransport, AsyncClient

from homeserver.core.config import Settings
from homeserver.core.health import get_db_status
from homeserver.main import create_app


async def test_health_returns_ok() -> None:
    settings = Settings(database_url="postgresql://u@h/db", home_lat=55.68, home_lon=12.57)
    app = create_app(settings)
    app.dependency_overrides[get_db_status] = lambda: "up"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "up"}
    assert app.state.settings is settings
