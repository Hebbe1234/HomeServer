import asyncio
import json
import logging
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request

from homeserver.core.auth import AuthMiddleware, AuthScope, required_scope
from homeserver.core.config import Settings
from tests.helpers import T0, FixedClock
from tests.unit.auth_helpers import FakeRepo, open_repo_for

LAN = ("10.0.0.50", 5000)
OUTSIDE = ("203.0.113.9", 5000)


def settings(**extra: object) -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        auth_enforce=True,
        trusted_networks="10.0.0.0/24",
        **extra,  # type: ignore[arg-type]
    )


class FakeMcp:
    async def list_tools(self) -> list[Any]:
        def tool(name: str, read_only: bool) -> Any:
            return SimpleNamespace(name=name, annotations=SimpleNamespace(read_only_hint=read_only))

        return [tool("get_weather", True), tool("add_goal", False)]


def build(repo: FakeRepo, cfg: Settings | None = None, clock: FixedClock | None = None) -> FastAPI:
    app = FastAPI()
    app.state.open_repo = open_repo_for(repo)
    app.state.web_mounted = False

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/feed/calendar.ics")
    def feed() -> dict[str, str]:
        return {"ok": "feed"}

    @app.get("/brief/feed.xml")
    def podcast() -> dict[str, str]:
        return {"ok": "podcast"}

    @app.get("/brief/audio/{day}.mp3")
    def podcast_audio(day: str) -> dict[str, str]:
        return {"ok": day}

    @app.post("/do")
    def do() -> dict[str, str]:
        return {"ok": "done"}

    @app.delete("/rm")
    def rm() -> dict[str, str]:
        return {"ok": "removed"}

    @app.post("/admin/undo")
    def undo() -> dict[str, str]:
        return {"ok": "undone"}

    @app.post("/mcp")
    async def mcp(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.add_middleware(
        AuthMiddleware,
        settings=cfg or settings(),
        clock=clock or FixedClock(),
        open_repo=lambda: app.state.open_repo,
        routes=lambda: app.router.routes,
        web_mounted=lambda: app.state.web_mounted,
        mcp_tools=lambda: FakeMcp(),
    )
    return app


def client(app: FastAPI, peer: tuple[str, int] = OUTSIDE) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=peer), base_url="http://localhost"
    )


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_anonymous_outside_the_lan_is_denied_with_401() -> None:
    async with client(build(FakeRepo())) as c:
        r = await c.get("/ping")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


async def test_health_is_public() -> None:
    async with client(build(FakeRepo())) as c:
        assert (await c.get("/health")).status_code == 200


@pytest.mark.parametrize(
    ("scope", "method", "path", "status"),
    [
        ("read", "GET", "/ping", 200),
        ("read", "POST", "/do", 403),
        ("read", "DELETE", "/rm", 403),
        ("write:additive", "POST", "/do", 200),
        ("write:additive", "DELETE", "/rm", 403),
        ("write:additive", "POST", "/admin/undo", 403),
        ("write:destructive", "DELETE", "/rm", 200),
        ("write:destructive", "POST", "/admin/undo", 200),
        ("admin", "DELETE", "/rm", 200),
        ("write:destructive", "GET", "/admin/retyped", 403),
        ("write:destructive", "POST", "/admin/retyped/3/dismiss", 403),
    ],
)
async def test_scopes_gate_by_method(scope: str, method: str, path: str, status: int) -> None:
    repo = FakeRepo()
    token = repo.add(scope)
    async with client(build(repo)) as c:
        r = await c.request(method, path, headers=auth(token))
    assert r.status_code == status


async def test_revoked_expired_unknown_and_wrong_secret_tokens_are_401() -> None:
    repo = FakeRepo()
    revoked = repo.add(revoked_at=T0)
    expired = repo.add(expires_at=T0 - timedelta(seconds=1))
    good = repo.add()
    wrong = good[:-3] + "xxx"
    unknown = "hs_deadbeef_" + "a" * 43
    async with client(build(repo)) as c:
        for bad in (revoked, expired, wrong, unknown, "garbage", ""):
            assert (await c.get("/ping", headers=auth(bad))).status_code == 401, bad
        assert (await c.get("/ping", headers=auth(good))).status_code == 200


async def test_revoking_cuts_the_token_off_on_the_next_request() -> None:
    repo = FakeRepo()
    token = repo.add()
    async with client(build(repo)) as c:
        assert (await c.get("/ping", headers=auth(token))).status_code == 200
        row = next(iter(repo.rows.values()))
        repo.rows[row.id] = type(row)(**{**row.__dict__, "revoked_at": T0})
        assert (await c.get("/ping", headers=auth(token))).status_code == 401


async def test_invalid_bearer_from_the_trusted_lan_does_not_fall_back_to_the_lan() -> None:
    async with client(build(FakeRepo()), LAN) as c:
        assert (await c.get("/ping")).status_code == 200
        assert (await c.get("/ping", headers=auth("hs_x_y"))).status_code == 401
        assert (await c.get("/ping", headers={"Authorization": "Bearer"})).status_code == 401
        assert (await c.get("/ping", headers={"Authorization": "Basic abc"})).status_code == 401


async def test_last_use_is_recorded_but_not_on_every_request() -> None:
    repo = FakeRepo()
    token = repo.add()
    async with client(build(repo)) as c:
        await c.get("/ping", headers=auth(token))
        await c.get("/ping", headers=auth(token))
    assert repo.commits == 1
    assert next(iter(repo.rows.values())).last_used_at == T0


async def test_trusted_lan_gets_read_and_additive_but_never_destructive() -> None:
    async with client(build(FakeRepo()), LAN) as c:
        assert (await c.get("/ping")).status_code == 200
        assert (await c.post("/do")).status_code == 200
        assert (await c.delete("/rm")).status_code == 403
        assert (await c.post("/admin/undo")).status_code == 403


@pytest.mark.parametrize(
    "header",
    [
        {"X-Forwarded-For": "10.0.0.7"},
        {"X-Forwarded-Host": "hub.example"},
        {"Forwarded": "for=10.0.0.7"},
        {"X-Real-IP": "10.0.0.7"},
        {"Tailscale-User-Login": "me@example.com"},
        {"Tailscale-User-Name": "Me"},
        {"Via": "1.1 proxy"},
        {"CF-Connecting-IP": "10.0.0.7"},
    ],
)
async def test_proxy_headers_make_a_lan_address_untrusted(header: dict[str, str]) -> None:
    async with client(build(FakeRepo()), LAN) as c:
        assert (await c.get("/ping", headers=header)).status_code == 401


async def test_tailscale_serve_from_the_servers_own_lan_ip_must_authenticate() -> None:
    """`tailscale serve` proxies from the server's LAN IP (inside the trusted CIDR) with headers."""
    repo = FakeRepo()
    token = repo.add("write:additive")
    cfg = settings()
    tailscale = {
        "X-Forwarded-For": "100.101.102.103",
        "Tailscale-User-Login": "owner@example.com",
        "Tailscale-User-Name": "Owner",
    }
    async with client(build(repo, cfg), ("10.0.0.50", 40000)) as c:
        assert (await c.get("/ping", headers=tailscale)).status_code == 401
        assert (await c.post("/do", headers=tailscale)).status_code == 401
        # With a valid token the same proxied request is fine.
        assert (await c.get("/ping", headers={**tailscale, **auth(token)})).status_code == 200


UNTRUSTABLE_PEERS = [
    ("127.0.0.1", 1),
    ("::1", 1),
    ("0.0.0.0", 1),  # noqa: S104
    ("testclient", 1),
]


@pytest.mark.parametrize("peer", UNTRUSTABLE_PEERS)
async def test_loopback_and_non_ip_clients_are_never_trusted_by_cidr(peer: tuple[str, int]) -> None:
    async with client(build(FakeRepo()), peer) as c:
        assert (await c.get("/ping")).status_code == 401


async def test_ipv4_mapped_ipv6_address_is_matched_against_ipv4_cidrs() -> None:
    async with client(build(FakeRepo()), ("::ffff:10.0.0.50", 1)) as c:
        assert (await c.get("/ping")).status_code == 200


async def test_excluded_addresses_inside_the_trusted_range_must_authenticate() -> None:
    cfg = settings(untrusted_addresses="10.0.0.183")
    async with client(build(FakeRepo(), cfg), ("10.0.0.183", 1)) as c:
        assert (await c.get("/ping")).status_code == 401
    async with client(build(FakeRepo(), cfg), ("10.0.0.50", 1)) as c:
        assert (await c.get("/ping")).status_code == 200


async def test_nobody_is_trusted_without_configured_networks() -> None:
    cfg = Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        auth_enforce=True,
    )
    async with client(build(FakeRepo(), cfg), LAN) as c:
        assert (await c.get("/ping")).status_code == 401


async def test_enforce_off_lets_everything_through_but_logs_the_denial(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cfg = settings()
    cfg = cfg.model_copy(update={"auth_enforce": False})
    with caplog.at_level(logging.WARNING, logger="homeserver.auth"):
        async with client(build(FakeRepo(), cfg)) as c:
            assert (await c.get("/ping")).status_code == 200
    assert "auth_denied enforce=False method=GET path=/ping client=203.0.113.9" in caplog.text


async def test_denials_log_no_secrets(caplog: pytest.LogCaptureFixture) -> None:
    repo = FakeRepo()
    token = repo.add("read")
    secret = token.rsplit("_", 1)[1]
    with caplog.at_level(logging.DEBUG):
        async with client(build(repo)) as c:
            await c.post(
                "/do?key=querysecret",
                headers={**auth(token), "Cookie": "session=cookiesecret"},
                content=b"notebody",
            )
            await c.get("/ping", headers=auth("hs_aaaa_" + "z" * 43))
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("homeserver"))
    assert "auth_denied" in text
    for leaked in (secret, token, "cookiesecret", "querysecret", "notebody", "z" * 43):
        assert leaked not in text


def mcp_call(name: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name}}


async def test_mcp_tool_calls_map_to_scopes_and_the_body_still_reaches_the_app() -> None:
    repo = FakeRepo()
    read, additive = repo.add("read", name="r"), repo.add("write:additive", name="a")
    async with client(build(repo)) as c:
        ok = await c.post("/mcp", headers=auth(read), json=mcp_call("get_weather"))
        assert ok.status_code == 200 and ok.json()["bytes"] > 10  # body replayed intact
        assert (
            await c.post("/mcp", headers=auth(read), json=mcp_call("add_goal"))
        ).status_code == 403
        assert (
            await c.post("/mcp", headers=auth(read), json=mcp_call("new_tool"))
        ).status_code == 403
        assert (
            await c.post("/mcp", headers=auth(additive), json=mcp_call("add_goal"))
        ).status_code == 200
        batch = [mcp_call("get_weather"), mcp_call("add_goal")]
        assert (await c.post("/mcp", headers=auth(read), json=batch)).status_code == 403
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        assert (await c.post("/mcp", headers=auth(read), json=init)).status_code == 200
        assert (await c.post("/mcp")).status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "scope"),
    [
        ("GET", "/x", AuthScope.READ),
        ("HEAD", "/x", AuthScope.READ),
        ("POST", "/x", AuthScope.WRITE_ADDITIVE),
        ("PUT", "/x", AuthScope.WRITE_ADDITIVE),
        ("DELETE", "/x", AuthScope.WRITE_DESTRUCTIVE),
        ("PATCH", "/x", AuthScope.WRITE_DESTRUCTIVE),
        ("PROPFIND", "/x", AuthScope.WRITE_DESTRUCTIVE),
        ("POST", "/admin/undo", AuthScope.WRITE_DESTRUCTIVE),
        ("GET", "/auth/tokens", AuthScope.ADMIN),
        ("GET", "/admin/exposure", AuthScope.ADMIN),
        ("POST", "/papercuts", AuthScope.WRITE_ADDITIVE),
        ("GET", "/papercuts", AuthScope.ADMIN),
        ("POST", "/papercuts/7/dismiss", AuthScope.ADMIN),
        ("GET", "/admin/pruning", AuthScope.ADMIN),
        ("POST", "/admin/pruning/source:weather", AuthScope.ADMIN),
        ("GET", "/admin/retyped", AuthScope.ADMIN),
        ("POST", "/admin/retyped/3/accept", AuthScope.ADMIN),
        ("POST", "/admin/retyped/3/edit", AuthScope.ADMIN),
        ("POST", "/admin/retyped/3/dismiss", AuthScope.ADMIN),
    ],
)
def test_required_scope(method: str, path: str, scope: AuthScope) -> None:
    assert required_scope(method, path) == scope


# --- Caddy overlay: a LAN request through the trusted proxy keeps the LAN's trust (#623) ---

CADDY = ("172.18.0.5", 40000)
CADDY_PROXY = {
    "X-Forwarded-For": "10.0.0.60",
    "X-Forwarded-Proto": "https",
    "X-Forwarded-Host": "hub.lan",
}


async def test_lan_client_through_the_trusted_proxy_is_trusted() -> None:
    cfg = settings(trusted_proxy_hosts="172.18.0.5")
    async with client(build(FakeRepo(), cfg), CADDY) as c:
        assert (await c.get("/ping", headers=CADDY_PROXY)).status_code == 200
        assert (await c.post("/do", headers=CADDY_PROXY)).status_code == 200
        assert (await c.delete("/rm", headers=CADDY_PROXY)).status_code == 403


async def test_outside_client_through_the_trusted_proxy_must_authenticate() -> None:
    cfg = settings(trusted_proxy_hosts="172.18.0.5")
    headers = {**CADDY_PROXY, "X-Forwarded-For": "203.0.113.9"}
    async with client(build(FakeRepo(), cfg), CADDY) as c:
        assert (await c.get("/ping", headers=headers)).status_code == 401


@pytest.mark.parametrize(
    "extra",
    [
        {"X-Forwarded-For": "10.0.0.60, 10.0.0.61"},  # a chain, not set by Caddy
        {"X-Forwarded-For": "not-an-ip"},
        {"Tailscale-User-Login": "owner@example.com"},
        {"Forwarded": "for=10.0.0.60"},
        {"X-Real-IP": "10.0.0.60"},
        {"Via": "1.1 proxy"},
        {"CF-Connecting-IP": "10.0.0.60"},
        {"X-Forwarded-For": "10.0.0.50"},  # the server's own address is excluded
    ],
)
async def test_proxied_requests_with_extra_hints_or_excluded_clients_are_untrusted(
    extra: dict[str, str],
) -> None:
    cfg = settings(trusted_proxy_hosts="172.18.0.5", untrusted_addresses="10.0.0.50")
    async with client(build(FakeRepo(), cfg), CADDY) as c:
        assert (await c.get("/ping", headers={**CADDY_PROXY, **extra})).status_code == 401


async def test_forwarded_headers_from_anyone_but_the_trusted_proxy_are_ignored() -> None:
    cfg = settings(trusted_proxy_hosts="172.18.0.5")
    async with client(build(FakeRepo(), cfg), ("172.18.0.99", 1)) as c:
        assert (await c.get("/ping", headers=CADDY_PROXY)).status_code == 401
    async with client(build(FakeRepo(), cfg), LAN) as c:  # direct LAN peer with a spoofed header
        assert (await c.get("/ping", headers=CADDY_PROXY)).status_code == 401


async def test_no_trusted_proxy_configured_means_forwarded_requests_stay_untrusted() -> None:
    async with client(build(FakeRepo()), CADDY) as c:
        assert (await c.get("/ping", headers=CADDY_PROXY)).status_code == 401


async def test_mcp_receive_after_the_replayed_body_waits_on_the_real_channel() -> None:
    """The MCP app polls receive() until http.disconnect; a replay that keeps answering with
    empty requests spins the event loop forever and freezes the whole app."""
    repo = FakeRepo()
    read = repo.add("read", name="r")
    app = build(repo)
    seen: list[dict[str, Any]] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen.append(await receive())
        seen.append(await receive())
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    sent: list[dict[str, Any]] = [
        {"type": "http.request", "body": json.dumps(mcp_call("get_weather")).encode()},
        {"type": "http.disconnect"},
    ]

    async def receive() -> dict[str, Any]:
        return sent.pop(0)

    async def send(message: dict[str, Any]) -> None:
        pass

    # Swap the inner app so the test sees exactly what the middleware hands down.
    node: Any = app.build_middleware_stack()
    while hasattr(node, "app") and not isinstance(node, AuthMiddleware):
        node = node.app
    node._app = inner
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mcp",
        "query_string": b"",
        "headers": [(b"authorization", f"Bearer {read}".encode()), (b"host", b"localhost")],
        "client": OUTSIDE,
        "server": ("localhost", 80),
        "scheme": "http",
    }
    await asyncio.wait_for(node(scope, receive, send), timeout=2)
    assert [m["type"] for m in seen] == ["http.request", "http.disconnect"]
    assert json.loads(seen[0]["body"])["params"]["name"] == "get_weather"
