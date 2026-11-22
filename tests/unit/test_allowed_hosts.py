import httpx
import pytest

from homeserver.core.config import Settings
from homeserver.main import create_app

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "t", "version": "0"},
    },
}


def make_settings(**extra: object) -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        **extra,  # type: ignore[arg-type]
    )


async def get(settings: Settings, host: str, path: str = "/nope") -> httpx.Response:
    app = create_app(settings)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=f"http://{host}"
    ) as client:
        return await client.get(path)


def test_allowed_hosts_default_is_loopback_only() -> None:
    assert make_settings().allowed_host_list == ["localhost", "127.0.0.1"]


def test_allowed_hosts_parses_comma_separated_and_trims() -> None:
    settings = make_settings(allowed_hosts=" a.lan , 192.168.1.5 ,,")
    assert settings.allowed_host_list == ["a.lan", "192.168.1.5"]


async def test_unlisted_host_is_rejected_on_rest() -> None:
    response = await get(make_settings(), "evil.example")
    assert response.status_code == 400


async def test_listed_host_reaches_the_app() -> None:
    response = await get(make_settings(allowed_hosts="homeserver.lan"), "homeserver.lan:8000")
    assert response.status_code == 404  # routed, then simply an unknown path


@pytest.mark.parametrize(
    ("host", "expected"), [("homeserver.lan:8000", True), ("evil.example:8000", False)]
)
async def test_mcp_checks_host_header(host: str, expected: bool) -> None:
    app = create_app(make_settings(allowed_hosts="homeserver.lan"))
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=f"http://{host}"
        ) as client,
        app.state.mcp.session_manager.run(),
    ):
        response = await client.post(
            "/mcp",
            json=INIT,
            headers={"accept": "application/json, text/event-stream"},
        )
    assert (response.status_code == 200) is expected
