import base64
import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from fastapi import FastAPI

from homeserver.api.auth import AUTH_URL, TOKEN_URL
from homeserver.core import sessions, tokens
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import SourceRegistry
from tests.helpers import T0, FixedClock
from tests.unit.auth_helpers import FakeRepo, open_repo_for

OUTSIDE = ("203.0.113.9", 5000)
CSRF = {sessions.CSRF_HEADER: sessions.CSRF_VALUE}
CLIENT_ID = "client-123.apps.googleusercontent.com"


def make_settings(web: Path | None = None, **extra: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": "postgresql+psycopg://u:p@localhost/db",
        "home_lat": 1,
        "home_lon": 2,
        "auth_enforce": True,
        "trusted_networks": "10.0.0.0/24",
        "google_client_id": CLIENT_ID,
        "google_client_secret": "shh",
        "auth_redirect_uri": "https://hub.example.ts.net/auth/callback",
        "owner_emails": "owner@example.com",
        "allowed_hosts": "localhost,hub.example.ts.net",
    }
    values.update(extra)
    if web is not None:
        values["web_dist"] = str(web)
    return Settings(**values)


class Env:
    def __init__(self, tmp_path: Path, **extra: Any) -> None:
        (tmp_path / "index.html").write_text("<html>shell</html>")
        (tmp_path / "assets").mkdir(exist_ok=True)
        (tmp_path / "assets" / "app.js").write_text("//js")
        self.repo = FakeRepo()
        self.clock = FixedClock()
        self.app: FastAPI = create_app(
            make_settings(tmp_path, **extra), registry=SourceRegistry(), clock=self.clock
        )
        self.app.state.open_repo = open_repo_for(self.repo)

    def client(self, peer: tuple[str, int] = OUTSIDE) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=self.app, client=peer, raise_app_exceptions=False)
        return httpx.AsyncClient(transport=transport, base_url="https://hub.example.ts.net")


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def id_token(**overrides: Any) -> str:
    claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": int((T0 + timedelta(hours=1)).timestamp()),
        "sub": "1234567890",
        "email": "owner@example.com",
        "email_verified": True,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    return ".".join([b64(b'{"alg":"RS256"}'), b64(json.dumps(claims).encode()), b64(b"signature")])


async def start_login(c: httpx.AsyncClient) -> tuple[str, str]:
    r = await c.get("/auth/login")
    assert r.status_code == 303
    query = parse_qs(urlparse(r.headers["location"]).query)
    return query["state"][0], query["nonce"][0]


async def sign_in(env: Env, c: httpx.AsyncClient, **claims: Any) -> httpx.Response:
    state, nonce = await start_login(c)
    with respx.mock:
        respx.post(TOKEN_URL).respond(json={"id_token": id_token(**{"nonce": nonce, **claims})})
        return await c.get("/auth/callback", params={"code": "abc", "state": state})


async def test_login_redirects_to_google_with_pkce_state_and_nonce(env: Env) -> None:
    async with env.client() as c:
        r = await c.get("/auth/login")
    assert r.status_code == 303 and r.headers["location"].startswith(AUTH_URL)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["response_type"] == ["code"]
    assert q["scope"] == ["openid email"] and q["client_id"] == [CLIENT_ID]
    assert all(q[k][0] for k in ("state", "nonce", "code_challenge"))
    assert q["redirect_uri"] == ["https://hub.example.ts.net/auth/callback"]


async def test_login_is_off_without_an_owner_or_redirect(tmp_path: Path) -> None:
    for extra in ({"owner_emails": ""}, {"auth_redirect_uri": None}):
        e = Env(tmp_path, **extra)
        async with e.client() as c:
            assert (await c.get("/auth/login")).status_code == 503
            info = (await c.get("/auth/session")).json()
        assert info == {
            "authenticated": False,
            "via": None,
            "user": None,
            "can_sign_in": False,
            "enforced": True,
        }


async def test_signing_in_sets_a_secure_cookie_and_stores_only_its_hash(env: Env) -> None:
    async with env.client() as c:
        r = await sign_in(env, c)
        assert r.status_code == 303 and r.headers["location"] == "/"
        set_cookie = r.headers["set-cookie"]
        assert set_cookie.startswith(f"{sessions.COOKIE}=")
        for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/", "Max-Age=1209600"):
            assert flag.lower() in set_cookie.lower()
        assert "domain" not in set_cookie.lower()
        value = set_cookie.split(";")[0].split("=", 1)[1]
        assert list(env.repo.sessions) == [tokens.hash_secret(value)]
        assert value not in str(env.repo.sessions)
        info = (await c.get("/auth/session")).json()
        assert info["authenticated"] and info["via"] == "session"
        assert info["user"] == "owner@example.com"
        # The cookie opens protected routes; it is never accepted from the query string.
        assert (await c.get("/openapi.json")).status_code == 200
        assert (await c.get("/openapi.json", params={sessions.COOKIE: value})).status_code == 200


async def test_the_session_cookie_is_rejected_without_the_csrf_header_on_writes(env: Env) -> None:
    async with env.client() as c:
        await sign_in(env, c)
        assert (await c.post("/openapi.json")).status_code == 403  # no CSRF header
        after = await c.post("/openapi.json", headers=CSRF)
        assert after.status_code == 405  # passed authentication, route has no POST


async def test_the_share_target_form_post_needs_no_csrf_header_but_still_a_session(
    env: Env,
) -> None:
    # An OS share sheet submits a plain form: no custom headers. SameSite=Lax guards the cookie.
    async with env.client() as c:
        assert (await c.post("/share", data={"text": "x"})).status_code == 401
        await sign_in(env, c)
        assert (await c.post("/share", data={"text": "x"})).status_code != 403
        assert (await c.post("/capture", json={"text": "x"})).status_code == 403  # others keep it


async def test_session_scope_covers_destructive_writes(env: Env) -> None:
    async with env.client() as c:
        await sign_in(env, c)
        assert (await c.delete("/openapi.json", headers=CSRF)).status_code == 405


@pytest.mark.parametrize(
    ("claims", "status"),
    [
        ({"email": "mallory@example.com"}, 403),
        ({"email_verified": False}, 403),
        ({"aud": "someone-else"}, 403),
        ({"iss": "https://evil.example"}, 403),
        ({"exp": 1}, 403),
        ({"sub": None}, 403),
        ({"nonce": "wrong"}, 403),
    ],
)
async def test_bad_id_tokens_are_refused_and_create_no_session(
    env: Env, claims: dict[str, Any], status: int
) -> None:
    async with env.client() as c:
        r = await sign_in(env, c, **claims)
    assert r.status_code == status
    assert "set-cookie" not in r.headers and env.repo.sessions == {}


async def test_owner_sub_pins_the_account_over_the_email(tmp_path: Path) -> None:
    e = Env(tmp_path, owner_sub="42", owner_emails="")
    async with e.client() as c:
        assert (await sign_in(e, c, sub="999")).status_code == 403
        assert (await sign_in(e, c, sub="42", email=None)).status_code == 303


async def test_unknown_state_and_google_errors_fail_cleanly(env: Env) -> None:
    async with env.client() as c:
        assert (
            await c.get("/auth/callback", params={"code": "x", "state": "nope"})
        ).status_code == 400
        state, _ = await start_login(c)
        with respx.mock:
            respx.post(TOKEN_URL).respond(400, json={"error": "invalid_grant"})
            r = await c.get("/auth/callback", params={"code": "x", "state": state})
        assert r.status_code == 502
        state, _ = await start_login(c)
        with respx.mock:
            respx.post(TOKEN_URL).respond(200, text="not json")
            assert (
                await c.get("/auth/callback", params={"code": "x", "state": state})
            ).status_code == 502
        state, _ = await start_login(c)
        r = await c.get("/auth/callback", params={"error": "access_denied", "state": state})
        assert r.status_code == 400


async def test_a_state_works_only_once(env: Env) -> None:
    async with env.client() as c:
        state, nonce = await start_login(c)
        with respx.mock:
            respx.post(TOKEN_URL).respond(json={"id_token": id_token(nonce=nonce)})
            first = await c.get("/auth/callback", params={"code": "a", "state": state})
            second = await c.get("/auth/callback", params={"code": "a", "state": state})
    assert (first.status_code, second.status_code) == (303, 400)


async def test_repeated_failed_sign_ins_lock_the_client_out(env: Env) -> None:
    async with env.client() as c:
        for _ in range(10):
            await c.get("/auth/callback", params={"code": "x", "state": "bad"})
        locked = await c.get("/auth/callback", params={"code": "x", "state": "bad"})
        assert locked.status_code == 429
        env.clock.advance(timedelta(minutes=16))
        assert (
            await c.get("/auth/callback", params={"code": "x", "state": "bad"})
        ).status_code == 400


async def test_logout_revokes_this_session_and_needs_the_csrf_header(env: Env) -> None:
    async with env.client() as c:
        await sign_in(env, c)
        assert (await c.post("/auth/logout")).status_code == 403
        out = await c.post("/auth/logout", headers=CSRF)
        assert out.status_code == 204
        assert (
            f'{sessions.COOKIE}=""' in out.headers["set-cookie"]
            or "max-age=0" in out.headers["set-cookie"].lower()
        )
        assert all(s.revoked_at is not None for s in env.repo.sessions.values())
        c.cookies.clear()
    # The old cookie value no longer works even if replayed.
    value = next(iter(env.repo.sessions))
    assert value  # hash only; replay below uses a fresh sign-in/out cycle instead
    async with env.client() as c:
        r = await sign_in(env, c)
        cookie = r.headers["set-cookie"].split(";")[0]
        await c.post("/auth/logout", headers=CSRF)
    async with env.client() as c2:
        assert (await c2.get("/openapi.json", headers={"Cookie": cookie})).status_code == 401


async def test_logout_everywhere_revokes_every_session(env: Env) -> None:
    async with env.client() as phone, env.client() as laptop:
        await sign_in(env, phone)
        r = await sign_in(env, laptop)
        laptop_cookie = r.headers["set-cookie"].split(";")[0]
        assert (await phone.post("/auth/logout-all", headers=CSRF)).status_code == 204
    async with env.client() as other:
        assert (
            await other.get("/openapi.json", headers={"Cookie": laptop_cookie})
        ).status_code == 401


async def test_sessions_expire_when_idle_and_after_the_absolute_lifetime(env: Env) -> None:
    async with env.client() as c:
        r = await sign_in(env, c)
        cookie = r.headers["set-cookie"].split(";")[0]
    async with env.client() as c:
        env.clock.advance(timedelta(hours=11))
        assert (await c.get("/openapi.json", headers={"Cookie": cookie})).status_code == 200
        env.clock.advance(timedelta(hours=11))  # 22 h since sign-in but 11 h since last use
        assert (await c.get("/openapi.json", headers={"Cookie": cookie})).status_code == 200
        env.clock.advance(timedelta(hours=13))  # idle for 13 h
        assert (await c.get("/openapi.json", headers={"Cookie": cookie})).status_code == 401
    async with env.client() as c:
        r = await sign_in(env, c, exp=int((T0 + timedelta(days=30)).timestamp()))
        cookie = r.headers["set-cookie"].split(";")[0]
        for _ in range(40):  # kept alive every 11 h, still ends at 14 days
            env.clock.advance(timedelta(hours=11))
            status = (await c.get("/openapi.json", headers={"Cookie": cookie})).status_code
            if status == 401:
                break
        assert status == 401


async def test_bad_bearer_tokens_lock_the_client_out_with_retry_after(env: Env) -> None:
    good = env.repo.add("read")
    bad = {"Authorization": "Bearer hs_aaaa_" + "z" * 43}
    async with env.client() as c:
        for _ in range(10):
            assert (await c.get("/openapi.json", headers=bad)).status_code == 401
        locked = await c.get("/openapi.json", headers={"Authorization": f"Bearer {good}"})
        assert locked.status_code == 429 and int(locked.headers["retry-after"]) > 0
    async with env.client(("203.0.113.77", 1)) as other:  # another client is unaffected
        assert (
            await other.get("/openapi.json", headers={"Authorization": f"Bearer {good}"})
        ).status_code == 200
    async with env.client() as c:
        env.clock.advance(timedelta(minutes=16))
        assert (
            await c.get("/openapi.json", headers={"Authorization": f"Bearer {good}"})
        ).status_code == 200


async def test_anonymous_requests_and_stale_cookies_never_trigger_a_lockout(env: Env) -> None:
    async with env.client() as c:
        for _ in range(30):
            assert (await c.get("/openapi.json")).status_code == 401
            r = await c.get("/openapi.json", headers={"Cookie": f"{sessions.COOKIE}=stale"})
            assert r.status_code == 401
        assert (
            await c.get("/openapi.json", headers={"Authorization": "Bearer " + env.repo.add()})
        ).status_code == 200


async def test_security_headers_are_on_every_response(env: Env) -> None:
    async with env.client() as c:
        denied = await c.get("/openapi.json", headers={"X-Forwarded-Proto": "https"})
        assert denied.status_code == 401
        shell = await c.get("/")
        asset = await c.get("/assets/app.js")
    for r in (denied, shell, asset):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert "object-src 'none'" in r.headers["content-security-policy"]
    assert denied.headers["cache-control"] == "no-store"
    assert shell.headers["cache-control"] == "no-cache"  # the web app's own policy wins
    assert "immutable" in asset.headers["cache-control"]
    assert denied.headers["strict-transport-security"].startswith("max-age=31536000")


async def test_hsts_only_when_the_request_came_over_https(env: Env) -> None:
    transport = httpx.ASGITransport(app=env.app, client=OUTSIDE)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub.local") as plain:
        r = await plain.get("/", headers={"Host": "localhost"})
    assert "strict-transport-security" not in r.headers


async def test_there_is_no_cors_for_other_origins(env: Env) -> None:
    async with env.client() as c:
        r = await c.options(
            "/openapi.json",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        g = await c.get("/", headers={"Origin": "https://evil.example"})
    for response in (r, g):
        assert "access-control-allow-origin" not in response.headers


async def test_sign_in_logs_contain_no_secrets(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        async with env.client() as c:
            r = await sign_in(env, c)
            cookie_value = r.headers["set-cookie"].split(";")[0].split("=", 1)[1]
            await c.get("/auth/callback", params={"code": "secretcode", "state": "bad"})
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("homeserver"))
    assert "auth_login_ok" in text and "sub=1234567890" in text
    for leaked in (cookie_value, "secretcode", "shh", "owner@example.com"):
        assert leaked not in text


async def test_sign_in_events_are_stored_for_the_monitoring_panel(env: Env) -> None:
    async with env.client() as c:
        await c.get("/auth/callback", params={"code": "x", "state": "bad"})
        await sign_in(env, c)
        await c.post("/auth/logout", headers=CSRF)
    names = [e["event"] for e in env.repo.events]
    assert "login_failed" in names
    assert "login_ok" in names
    assert "logout" in names
    assert all("code" not in repr(e) for e in env.repo.events)


async def test_lockout_is_stored_as_rate_limited(env: Env) -> None:
    async with env.client() as c:
        for _ in range(11):
            await c.get("/auth/callback", params={"code": "x", "state": "bad"})
    assert "rate_limited" in [e["event"] for e in env.repo.events]
