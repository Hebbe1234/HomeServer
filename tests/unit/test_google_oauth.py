from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import respx

from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import SourceRegistry
from tests.helpers import T0, FixedClock

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
REDIRECT = "http://homeserver.lan:8000/oauth/google/callback"
SECRET = "client-secret-value"  # noqa: S105 - fake test value
REFRESH = "refresh-token-value"


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


class FakeRepo:
    def __init__(self) -> None:
        self.session = FakeSession()
        self.saved: list[tuple[str, str, str]] = []

    def set_oauth_token(self, provider: str, refresh_token: str, scope: str, at: Any) -> None:
        self.saved.append((provider, refresh_token, scope))


def make_client(
    configured: bool = True, host: str = "localhost"
) -> tuple[httpx.AsyncClient, FakeRepo, FixedClock]:
    extra: dict[str, Any] = (
        {
            "google_client_id": "client-id",
            "google_client_secret": SECRET,
            "google_redirect_uri": REDIRECT,
            "allowed_hosts": f"localhost,{host}",
        }
        if configured
        else {}
    )
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost/db", home_lat=1, home_lon=2, **extra
    )
    clock = FixedClock(T0)
    app = create_app(settings, SourceRegistry(), clock)
    repo = FakeRepo()

    @contextmanager
    def open_repo() -> Iterator[FakeRepo]:
        yield repo

    app.state.open_repo = open_repo
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=f"http://{host}", follow_redirects=False
    )
    return client, repo, clock


async def start(client: httpx.AsyncClient) -> str:
    response = await client.get("/oauth/google/start")
    assert response.status_code == 307
    return parse_qs(urlparse(response.headers["location"]).query)["state"][0]


async def test_start_redirects_to_consent_url() -> None:
    client, _, _ = make_client()
    async with client:
        response = await client.get("/oauth/google/start")
    assert response.status_code == 307
    location = urlparse(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == AUTH_URL
    query = parse_qs(location.query)
    assert query["client_id"] == ["client-id"]
    assert query["redirect_uri"] == [REDIRECT]
    assert query["response_type"] == ["code"]
    assert query["scope"] == ["https://www.googleapis.com/auth/calendar.readonly"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert len(query["state"][0]) >= 32
    assert SECRET not in response.headers["location"]


async def test_start_uses_a_fresh_state_each_time() -> None:
    client, _, _ = make_client()
    async with client:
        assert await start(client) != await start(client)


async def test_not_configured_returns_503() -> None:
    client, _, _ = make_client(configured=False)
    async with client:
        assert (await client.get("/oauth/google/start")).status_code == 503
        assert (await client.get("/oauth/google/callback?code=c&state=s")).status_code == 503


async def test_callback_rejects_missing_or_unknown_state() -> None:
    client, repo, _ = make_client()
    async with client:
        await start(client)
        assert (await client.get("/oauth/google/callback?code=c")).status_code == 400
        assert (await client.get("/oauth/google/callback?code=c&state=bogus")).status_code == 400
    assert repo.saved == []


async def test_callback_rejects_expired_state() -> None:
    from datetime import timedelta

    client, repo, clock = make_client()
    async with client:
        state = await start(client)
        clock.advance(timedelta(minutes=11))
        response = await client.get(f"/oauth/google/callback?code=c&state={state}")
    assert response.status_code == 400
    assert repo.saved == []


async def test_callback_exchanges_code_and_stores_refresh_token() -> None:
    client, repo, _ = make_client()
    async with client:
        state = await start(client)
        with respx.mock:
            route = respx.post(TOKEN_URL).respond(
                json={
                    "access_token": "at",
                    "refresh_token": REFRESH,
                    "scope": "https://www.googleapis.com/auth/calendar.readonly",
                }
            )
            response = await client.get(f"/oauth/google/callback?code=the-code&state={state}")
    assert response.status_code == 200
    assert REFRESH not in response.text
    assert repo.saved == [("google", REFRESH, "https://www.googleapis.com/auth/calendar.readonly")]
    assert repo.session.commits == 1
    sent = parse_qs(route.calls[0].request.content.decode())
    assert sent["code"] == ["the-code"]
    assert sent["grant_type"] == ["authorization_code"]
    assert sent["redirect_uri"] == [REDIRECT]
    assert sent["client_secret"] == [SECRET]


async def test_state_is_single_use() -> None:
    client, repo, _ = make_client()
    async with client:
        state = await start(client)
        with respx.mock:
            respx.post(TOKEN_URL).respond(json={"refresh_token": REFRESH, "scope": "s"})
            first = await client.get(f"/oauth/google/callback?code=c&state={state}")
            second = await client.get(f"/oauth/google/callback?code=c&state={state}")
    assert first.status_code == 200
    assert second.status_code == 400
    assert len(repo.saved) == 1


async def test_google_error_is_shown_without_secrets() -> None:
    client, repo, _ = make_client()
    async with client:
        state = await start(client)
        with respx.mock:
            respx.post(TOKEN_URL).respond(
                400,
                json={
                    "error": "invalid_grant",
                    "error_description": f"echo {SECRET} {REFRESH}",
                },
            )
            response = await client.get(f"/oauth/google/callback?code=c&state={state}")
    assert response.status_code == 502
    assert "invalid_grant" in response.text
    assert SECRET not in response.text
    assert REFRESH not in response.text
    assert repo.saved == []


async def test_consent_denied_by_user_is_reported() -> None:
    client, repo, _ = make_client()
    async with client:
        state = await start(client)
        response = await client.get(f"/oauth/google/callback?error=access_denied&state={state}")
    assert response.status_code == 400
    assert "access_denied" in response.text
    assert repo.saved == []


async def test_response_without_refresh_token_is_an_error() -> None:
    client, repo, _ = make_client()
    async with client:
        state = await start(client)
        with respx.mock:
            respx.post(TOKEN_URL).respond(json={"access_token": "at", "scope": "s"})
            response = await client.get(f"/oauth/google/callback?code=c&state={state}")
    assert response.status_code == 502
    assert repo.saved == []
