"""Every route of the built app must reject anonymous requests unless it is on the public list.

A new endpoint is therefore closed by default; opening one is a visible diff to PUBLIC below.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from starlette.routing import Mount

from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import SourceRegistry
from homeserver.tap import hash_token
from tests.unit.auth_helpers import FakeRepo, open_repo_for

# The reviewed public surface: liveness and the sign-in endpoints (the web shell is covered
# separately). Everything under /auth/ is public by prefix, so every route there is listed here.
PUBLIC = {
    ("GET", "/health"),
    ("HEAD", "/health"),
    ("GET", "/auth/login"),
    ("GET", "/auth/callback"),
    ("GET", "/auth/session"),
    ("POST", "/auth/logout"),
    ("POST", "/auth/logout-all"),
}
# Under /auth/ too (public by prefix) but they answer 401 "no browser session" to anyone who is not
# signed in with Google: the Access page's token and session management.
SESSION_ONLY = {
    ("GET", "/auth/tokens"),
    ("DELETE", "/auth/tokens/1"),
    ("GET", "/auth/feed"),
    ("GET", "/auth/exposure"),
    ("POST", "/auth/feed-token"),
    ("GET", "/auth/sessions"),
    ("DELETE", "/auth/sessions/1"),
}
# Opened by an NFC tag, which cannot sign in: the token in the URL is the credential, and the
# handler answers 404 without the right one.
TOKEN_IN_URL = {
    ("GET", "/tap/1"),
    ("GET", "/tap/1/undo"),
}
CATCH_ALL = "/{path:path}"
OUTSIDE = ("203.0.113.9", 5000)


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    (tmp_path / "index.html").write_text("<html>shell</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("//js")
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        auth_enforce=True,
        trusted_networks="10.0.0.0/24",
        web_dist=str(tmp_path),
    )
    built = create_app(settings, registry=SourceRegistry())
    built.state.open_repo = open_repo_for(FakeRepo())
    return built


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "1", path)


def flatten(routes: list[Any]) -> Iterator[tuple[str, set[str], bool]]:
    """(path, methods, is_mount) for every real route, looking inside FastAPI's included routers."""
    for route in routes:
        if hasattr(route, "effective_candidates"):  # fastapi's lazy include_router branch
            yield from flatten(route.effective_candidates())
        elif hasattr(route, "original_route"):  # an effective route context
            inner = route.starlette_route or route.original_route
            methods = getattr(route.original_route, "methods", None) or getattr(
                inner, "methods", None
            )
            yield (route.path or inner.path), set(methods or {"GET"}), isinstance(inner, Mount)
        else:
            yield (
                getattr(route, "path", ""),
                set(getattr(route, "methods", None) or {"GET"}),
                isinstance(route, Mount),
            )


def inventory(app: FastAPI) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for path, methods, is_mount in flatten(app.routes):
        if path == CATCH_ALL:
            continue
        if is_mount:
            found += [("GET", concrete(path) + "/x"), ("POST", concrete(path) + "/x")]
            continue
        found += [(method, concrete(path)) for method in methods]
    return found


def anonymous(app: FastAPI, peer: tuple[str, int] = OUTSIDE) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=peer, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://localhost")


def test_inventory_sees_every_route_the_openapi_schema_lists(app: FastAPI) -> None:
    routes = inventory(app)
    assert all(path.startswith("/") for _, path in routes)
    listed = {(m.upper(), concrete(p)) for p, ops in app.openapi()["paths"].items() for m in ops}
    assert listed <= set(routes), sorted(listed - set(routes))
    assert len(routes) > 60
    assert ("POST", "/tasks/1/complete") in routes
    assert ("GET", "/mcp/x") in routes


async def test_every_route_rejects_anonymous_requests_unless_public(app: FastAPI) -> None:
    open_routes: list[str] = []
    async with anonymous(app) as c:
        for method, path in inventory(app):
            if (method, path) in PUBLIC | TOKEN_IN_URL:
                continue
            response = await c.request(method, path)
            if response.status_code not in (401, 403):
                open_routes.append(f"{method} {path} -> {response.status_code}")
    assert open_routes == [], "routes reachable without credentials:\n" + "\n".join(open_routes)


def test_every_route_under_auth_is_on_the_reviewed_list(app: FastAPI) -> None:
    under_auth = {(m, p) for m, p in inventory(app) if p.startswith("/auth/")}
    assert under_auth <= PUBLIC | SESSION_ONLY, sorted(under_auth - PUBLIC - SESSION_ONLY)
    assert under_auth >= SESSION_ONLY


@pytest.mark.parametrize("token", ["", "wrong"])
async def test_token_in_url_routes_refuse_a_missing_or_wrong_token(
    app: FastAPI, token: str
) -> None:
    assert set(inventory(app)) >= TOKEN_IN_URL
    repo = FakeRepo()
    tag = SimpleNamespace(token_hash=hash_token("right"), enabled=True)
    repo.session.get = lambda _model, _id: tag
    app.state.open_repo = open_repo_for(repo)
    async with anonymous(app) as c:
        for method, path in TOKEN_IN_URL:
            response = await c.request(method, path, params={"t": token, "e": 1})
            assert response.status_code == 404, (method, path)
            assert response.json() == {"detail": "Not found"}
    assert repo.commits == 0


async def test_session_only_routes_refuse_anyone_without_a_browser_session(app: FastAPI) -> None:
    async with anonymous(app) as c:
        for method, path in SESSION_ONLY:
            response = await c.request(method, path)
            assert response.status_code == 401, (method, path)
            assert response.json()["detail"] == "no browser session"


async def test_bare_mcp_and_openapi_are_closed(app: FastAPI) -> None:
    async with anonymous(app) as c:
        for method, path in [
            ("POST", "/mcp"),
            ("GET", "/mcp"),
            ("GET", "/openapi.json"),
            ("GET", "/docs"),
            ("GET", "/redoc"),
            ("GET", "/api/anything"),
            ("GET", "/admin/ideas"),
            ("POST", "/anything-else"),
            ("DELETE", "/"),
        ]:
            assert (await c.request(method, path)).status_code in (401, 403), (method, path)


async def test_public_routes_are_reachable_anonymously(app: FastAPI) -> None:
    async with anonymous(app) as c:
        for method, path in PUBLIC:
            response = await c.request(method, path)
            if method == "POST":  # the handlers refuse a request without a session themselves
                assert response.json()["detail"] == "no browser session"
            else:
                assert response.status_code not in (401, 403)
        shell = await c.get("/")
        assert shell.status_code == 200 and "shell" in shell.text
        assert (await c.get("/some/client/route")).status_code == 200
        assert (await c.get("/assets/app.js")).status_code == 200
        assert (await c.get("/assets/missing.js")).status_code == 404  # not the shell, not a 401


async def test_the_lan_tablet_still_loads_the_day_screen_data_without_login(app: FastAPI) -> None:
    async with anonymous(app, ("10.0.0.50", 4000)) as c:
        assert (await c.get("/")).status_code == 200
        response = await c.get("/nope-not-a-route-xyz")
        assert response.status_code == 200  # SPA fallback


async def test_unauthenticated_requests_are_rejected_before_any_handler_runs(
    app: FastAPI,
) -> None:
    def explode() -> None:
        raise AssertionError("handler reached without authentication")

    app.state.open_repo = explode
    async with anonymous(app) as c:
        assert (await c.get("/sources")).status_code == 401
        assert (await c.post("/tasks/1/complete")).status_code == 401
