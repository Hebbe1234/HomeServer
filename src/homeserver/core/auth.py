"""Default-deny authentication for every HTTP request (REST, MCP mount and web catch-all).

A request is allowed when it is on the small public list, carries a valid machine token with a
sufficient scope, or arrives DIRECTLY from a trusted network (the kitchen tablets). Anything
that passed through a proxy (forwarding or Tailscale headers) is never trusted by address.
Design: docs/superpowers/specs/2026-11-26-remote-access-design.md.
"""

import asyncio
import ipaddress
import json
import logging
import re
import socket
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from http.cookies import CookieError, SimpleCookie
from typing import Any
from urllib.parse import parse_qs

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from homeserver.core import sessions, tokens
from homeserver.core.auth_events import AuthEventRecorder
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.core.ratelimit import FailureLimiter
from homeserver.store.db import OpenRepo

log = logging.getLogger("homeserver.auth")


class AuthScope(IntEnum):
    """Ordered: a higher scope includes every lower one.

    FEED_READ is outside that ladder: it sits below READ so it never satisfies a route's
    scope, and it is only ever honoured by the explicit feed rule (`FEED_PATH`, `?token=`).
    """

    FEED_READ = 0
    READ = 1
    WRITE_ADDITIVE = 2
    WRITE_DESTRUCTIVE = 3
    ADMIN = 4

    @property
    def label(self) -> str:
        return SCOPE_LABELS[self]

    @classmethod
    def parse(cls, label: str) -> "AuthScope":
        for scope, name in SCOPE_LABELS.items():
            if name == label:
                return scope
        raise ValueError(f"unknown scope {label!r}; use one of {', '.join(SCOPE_LABELS.values())}")


SCOPE_LABELS = {
    AuthScope.FEED_READ: "feed:read",
    AuthScope.READ: "read",
    AuthScope.WRITE_ADDITIVE: "write:additive",
    AuthScope.WRITE_DESTRUCTIVE: "write:destructive",
    AuthScope.ADMIN: "admin",
}

# The one route a feed:read token may open, and only through the query string (calendar apps
# cannot send headers). Every other route rejects such a token; normal tokens are rejected here.
FEED_PATH = "/feed/calendar.ics"
# The spoken-brief podcast: its feed and the MP3s it points at (podcast apps cannot send headers).
PODCAST_FEED_PATH = "/brief/feed.xml"
PODCAST_AUDIO_RE = re.compile(r"^/brief/audio/\d{4}-\d{2}-\d{2}\.mp3$")
FEED_QUERY_PARAM = "token"

# Exact public paths and public prefixes (the sign-in endpoints of #547 live under /auth/).
PUBLIC_PATHS = frozenset({"/health"})
PUBLIC_PREFIXES = ("/auth/",)
# NFC tap tags (#1464): iOS opens the bare URL, so the per-tag token in it is the credential.
TAP_RE = re.compile(r"^/tap/\d+(/undo)?$")
# First path segments that belong to the API: they never fall back to the public web shell.
API_SEGMENTS = frozenset(
    {"health", "weather", "tasks", "events", "sources", "oauth", "mcp", "today", "api", "admin"}
)
CATCH_ALL_PATH = "/{path:path}"
# Path overrides on top of the method rule (tokens/sessions management will live here).
PATH_SCOPES: dict[str, AuthScope] = {
    "/admin/undo": AuthScope.WRITE_DESTRUCTIVE,
    "/auth/tokens": AuthScope.ADMIN,
    "/admin/exposure": AuthScope.ADMIN,
}
# Reading or dismissing papercuts is for the owner; only logging one is an ordinary write.
PAPERCUTS_PATH = "/papercuts"
PAPERCUT_DISMISS_RE = re.compile(r"^/papercuts/\d+/dismiss$")
# The pruning review and its answers are for the owner only.
PRUNING_RE = re.compile(r"^/admin/pruning(/.*)?$")
# Retyped (repeated-instruction candidates) is owner-only too.
RETYPED_RE = re.compile(r"^/admin/retyped(/.*)?$")
# The backlog map search is owner-only too.
BACKLOG_RE = re.compile(r"^/admin/backlog(/.*)?$")
PROXY_HEADERS = frozenset(
    {
        "forwarded",
        "via",
        "x-real-ip",
        "true-client-ip",
        "x-client-ip",
        "x-original-forwarded-for",
    }
)
PROXY_HEADER_PREFIXES = ("x-forwarded-", "tailscale-", "cf-", "x-envoy-", "x-amzn-")
MAX_MCP_BODY = 1_000_000
TOUCH_EVERY_SECONDS = 60
# Form posts made by the OS share sheet cannot carry the CSRF header; SameSite=Lax guards them.
CSRF_EXEMPT_PATHS = frozenset({"/share"})


@dataclass(frozen=True)
class Decision:
    """Either a principal plus the (replayed) receive channel, or a denial."""

    principal: "Principal | None" = None
    receive: Receive | None = None
    reason: str = ""
    status: int = 401
    retry_after: int | None = None


@dataclass(frozen=True)
class Identity:
    principal: "Principal | None" = None
    bad_token: bool = False


@dataclass(frozen=True)
class Principal:
    kind: str  # "token" | "session" | "lan" | "feed"
    name: str
    scope: AuthScope
    session_id: str | None = None  # the stored hash of the session cookie


def required_scope(method: str, path: str) -> AuthScope:
    """The scope a request needs. Unknown verbs need the destructive scope (fail closed)."""
    clean = path.rstrip("/") or "/"
    override = PATH_SCOPES.get(clean)
    if (
        PAPERCUT_DISMISS_RE.match(clean)
        or PRUNING_RE.match(clean)
        or RETYPED_RE.match(clean)
        or BACKLOG_RE.match(clean)
        or (clean == PAPERCUTS_PATH and method.upper() in ("GET", "HEAD"))
    ):
        override = AuthScope.ADMIN
    base = {
        "GET": AuthScope.READ,
        "HEAD": AuthScope.READ,
        "OPTIONS": AuthScope.READ,
        "POST": AuthScope.WRITE_ADDITIVE,
        "PUT": AuthScope.WRITE_ADDITIVE,
    }.get(method.upper(), AuthScope.WRITE_DESTRUCTIVE)
    return max(base, override) if override is not None else base


def has_proxy_headers(headers: Headers) -> bool:
    for name in headers:
        lowered = name.lower()
        if lowered in PROXY_HEADERS or lowered.startswith(PROXY_HEADER_PREFIXES):
            return True
    return False


def client_address(scope: Scope) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    client = scope.get("client")
    if not client:
        return None
    try:
        address = ipaddress.ip_address(client[0])
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


Address = ipaddress.IPv4Address | ipaddress.IPv6Address

# Headers the trusted reverse proxy (Caddy) adds itself; anything else proxy-like is a red flag.
CADDY_HEADERS = frozenset({"x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"})


class ProxyResolver:
    """Addresses of the configured trusted proxy hosts, re-resolved at most every `ttl` seconds."""

    def __init__(self, hosts: list[str], ttl: float = 60.0) -> None:
        self._hosts = hosts
        self._ttl = ttl
        self._until = 0.0
        self._addresses: frozenset[Address] = frozenset()

    def addresses(self) -> frozenset[Address]:
        if not self._hosts:
            return self._addresses
        now = time.monotonic()
        if now >= self._until:
            found: set[Address] = set()
            for host in self._hosts:
                try:
                    found.add(ipaddress.ip_address(host))
                    continue
                except ValueError:
                    pass
                try:
                    for info in socket.getaddrinfo(host, None):
                        found.add(ipaddress.ip_address(info[4][0]))
                except (OSError, ValueError):
                    log.warning("auth_proxy_unresolved host=%s", host)
            self._addresses = frozenset(found)
            self._until = now + self._ttl
        return self._addresses


def forwarded_client(headers: Headers) -> Address | None:
    """The single X-Forwarded-For client of a request from the trusted proxy, else None."""
    for name in headers:
        lowered = name.lower()
        if lowered in CADDY_HEADERS:
            continue
        if lowered in PROXY_HEADERS or lowered.startswith(PROXY_HEADER_PREFIXES):
            return None
    values = headers.getlist("x-forwarded-for")
    if len(values) != 1 or "," in values[0]:
        return None
    try:
        address = ipaddress.ip_address(values[0].strip())
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def is_trusted_lan(
    scope: Scope,
    headers: Headers,
    networks: Iterable[ipaddress.IPv4Network | ipaddress.IPv6Network],
    excluded: Iterable[ipaddress.IPv4Network | ipaddress.IPv6Network] = (),
    proxies: Iterable[Address] = (),
) -> bool:
    """Direct request from a trusted network (or via a trusted proxy), never loopback."""
    address = client_address(scope)
    if address is None or address.is_loopback or address.is_unspecified:
        return False
    if address in set(proxies):
        address = forwarded_client(headers)
        if address is None or address.is_loopback or address.is_unspecified:
            return False
    elif has_proxy_headers(headers):
        return False
    if any(address in net for net in excluded if net.version == address.version):
        return False
    return any(address in net for net in networks if net.version == address.version)


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def client_key(scope: Scope) -> str:
    client = scope.get("client")
    return str(client[0]) if client else "-"


def session_cookie(headers: Headers) -> str | None:
    raw = headers.get("cookie")
    if not raw:
        return None
    jar: SimpleCookie = SimpleCookie()
    try:
        jar.load(raw)
    except CookieError:
        return None
    morsel = jar.get(sessions.COOKIE)
    return morsel.value if morsel is not None and morsel.value else None


def bearer(headers: Headers) -> str | None:
    value = headers.get("authorization")
    if value is None:
        return None
    scheme, _, credentials = value.partition(" ")
    if scheme.lower() != "bearer" or not credentials.strip():
        return ""  # present but malformed: must not fall back to the LAN rule
    return credentials.strip()


def is_feed_path(path: str) -> bool:
    """The routes a feed:read token may open: the calendar, the podcast feed and its MP3s."""
    return path in (FEED_PATH, PODCAST_FEED_PATH) or PODCAST_AUDIO_RE.match(path) is not None


def feed_query_token(scope: Scope) -> str | None:
    """The `?token=` value of a feed request; None unless this is a GET/HEAD of the feed route.

    Present-but-empty or repeated parameters come back as "" so they fail instead of falling
    through to another rule.
    """
    if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
        return None
    if not is_feed_path(scope["path"]):
        return None
    values = parse_qs(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True).get(
        FEED_QUERY_PARAM
    )
    if values is None:
        return None
    return values[0] if len(values) == 1 else ""


class AuthMiddleware:
    """Pure ASGI middleware so it also guards the mounted MCP app and the web catch-all."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        clock: Clock,
        open_repo: Callable[[], OpenRepo],
        routes: Callable[[], list[Any]],
        web_mounted: Callable[[], bool],
        mcp_tools: Callable[[], Any],
        limiter: FailureLimiter | None = None,
    ) -> None:
        self._limiter = limiter or FailureLimiter()
        self._app = app
        self._settings = settings
        self._networks = settings.trusted_network_list
        self._excluded = settings.untrusted_address_list
        self._proxies = ProxyResolver(settings.trusted_proxy_host_list)
        self._clock = clock
        self._events = AuthEventRecorder(open_repo)
        self._open_repo = open_repo
        self._routes = routes
        self._web_mounted = web_mounted
        self._mcp_tools = mcp_tools
        self._mcp_read_only: set[str] | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        method = "GET" if scope["type"] == "websocket" else scope["method"]
        path: str = scope["path"]
        headers = Headers(scope=scope)
        if self._is_public(scope, method, path):
            if path.startswith(PUBLIC_PREFIXES):
                # Sign-in endpoints protect themselves but need to know who is asking.
                found = await self._identify(scope, headers)
                if found.principal is not None:
                    scope["homeserver_principal"] = found.principal
            await self._app(scope, receive, send)
            return
        decision = await self._decide(scope, headers, method, path, receive)
        if decision.principal is not None and decision.receive is not None:
            scope["homeserver_principal"] = decision.principal
            await self._app(scope, decision.receive, send)
            return
        reason, status = decision.reason, decision.status
        self._log_denied(scope, method, path, reason)
        await asyncio.to_thread(
            self._events.record,
            self._clock.now(),
            "denied",
            client_key(scope),
            path=path,
            reason=reason,
            status=status,
            proxied=has_proxy_headers(Headers(scope=scope)),
        )
        if not self._settings.auth_enforce:
            await self._app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        extra = {"WWW-Authenticate": "Bearer"} if status == 401 else {}
        if decision.retry_after is not None:
            extra["Retry-After"] = str(decision.retry_after)
        response = JSONResponse({"detail": reason}, status_code=status, headers=extra)
        await response(scope, receive, send)

    def _is_public(self, scope: Scope, method: str, path: str) -> bool:
        if method in ("GET", "HEAD") and TAP_RE.match(path):
            return True
        if method in ("GET", "HEAD") and (path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)):
            return True
        if path.startswith(PUBLIC_PREFIXES):
            return True  # sign-in endpoints take POSTs too; they protect themselves
        if method not in ("GET", "HEAD") or not self._web_mounted():
            return False
        first = path.lstrip("/").split("/")[0]
        if first in API_SEGMENTS:
            return False
        for route in self._routes():
            if getattr(route, "path", None) == CATCH_ALL_PATH:
                continue
            match, _ = route.matches(scope)
            if match != Match.NONE:
                return False
        return True  # only the web catch-all would serve it: static files of the web shell

    async def _decide(
        self,
        scope: Scope,
        headers: Headers,
        method: str,
        path: str,
        receive: Receive,
    ) -> Decision:
        client = client_key(scope)
        now = self._clock.now()
        if bearer(headers) is not None or feed_query_token(scope) is not None:
            wait = self._limiter.locked_for(client, now)
            if wait is not None:
                return Decision(
                    reason="too many failed attempts",
                    status=429,
                    retry_after=int(wait.total_seconds()) + 1,
                )
        found = await self._identify(scope, headers)
        principal = found.principal
        if found.bad_token:
            if self._limiter.record_failure(client, now):
                log.warning("auth_locked_out client=%s", client)
            return Decision(reason="invalid, expired or revoked token")
        if principal is None:
            return Decision(reason="authentication required")
        if (
            principal.kind == "session"
            and method not in SAFE_METHODS
            and path not in CSRF_EXEMPT_PATHS
            and headers.get(sessions.CSRF_HEADER) != sessions.CSRF_VALUE
        ):
            return Decision(reason="missing CSRF header", status=403)
        need = required_scope(method, path)
        replay = receive
        if path == "/mcp" or path.startswith("/mcp/"):
            need, replay = await self._mcp_need(method, receive, need)
        if principal.kind == "feed":
            if not is_feed_path(path) or method not in ("GET", "HEAD"):
                return Decision(reason="feed token is not valid here")
            return Decision(principal=principal, receive=replay)
        if principal.scope < need:
            return Decision(reason=f"requires scope {need.label}", status=403)
        return Decision(principal=principal, receive=replay)

    async def _identify(self, scope: Scope, headers: Headers) -> Identity:
        """Who is asking: bearer token, then session cookie, then the trusted LAN."""
        presented = bearer(headers)
        if presented is not None:
            principal = await asyncio.to_thread(self._check_token, presented)
            return Identity(principal, bad_token=principal is None)
        feed_token = feed_query_token(scope)
        if feed_token is not None:
            # Decided here and nowhere else: a bad feed token never falls back to cookie or LAN.
            principal = await asyncio.to_thread(self._check_token, feed_token, feed=True)
            return Identity(principal, bad_token=principal is None)
        cookie = session_cookie(headers)
        if cookie is not None:
            principal = await asyncio.to_thread(self._check_session, cookie)
            if principal is not None:
                return Identity(principal)  # an unknown or stale cookie is not a failure to count
        if is_trusted_lan(
            scope, headers, self._networks, self._excluded, self._proxies.addresses()
        ):
            return Identity(Principal("lan", "trusted-lan", AuthScope.WRITE_ADDITIVE))
        return Identity()

    def _check_session(self, cookie: str) -> Principal | None:
        now: datetime = self._clock.now()
        session_hash = tokens.hash_secret(cookie)
        with self._open_repo()() as repo:
            row = repo.get_auth_session(session_hash)
            if row is None or row.revoked_at is not None or row.expires_at <= now:
                return None
            idle = (now - row.last_seen_at).total_seconds()
            if idle >= sessions.IDLE_TIMEOUT.total_seconds():
                return None
            if idle >= TOUCH_EVERY_SECONDS:
                repo.touch_auth_session(session_hash, now)
                repo.session.commit()
            return Principal(
                "session", row.email or row.subject, AuthScope.WRITE_DESTRUCTIVE, session_hash
            )

    def _check_token(self, presented: str, *, feed: bool = False) -> Principal | None:
        """Look a token up: feed:read tokens pass only with feed=True, all others only without."""
        parsed = tokens.parse(presented)
        if parsed is None:
            return None
        token_id, secret = parsed
        now: datetime = self._clock.now()
        with self._open_repo()() as repo:
            row = repo.get_api_token(token_id)
            stored = row.secret_hash if row is not None else tokens.hash_secret("x")
            ok = tokens.matches(secret, stored)  # compared even for unknown ids
            if row is None or not ok:
                return None
            if row.revoked_at is not None or (row.expires_at is not None and row.expires_at <= now):
                return None
            try:
                scope = AuthScope.parse(row.scope)
            except ValueError:
                return None
            if (scope is AuthScope.FEED_READ) != feed:
                return None
            if (
                row.last_used_at is None
                or (now - row.last_used_at).total_seconds() >= TOUCH_EVERY_SECONDS
            ):
                repo.touch_api_token(token_id, now)
                repo.session.commit()
            return Principal("feed" if feed else "token", row.name, scope)

    async def _mcp_need(
        self, method: str, receive: Receive, base: AuthScope
    ) -> tuple[AuthScope, Receive]:
        """MCP tools/call maps to a scope by tool annotation; unknown tools need additive."""
        if method != "POST":
            return AuthScope.READ, receive
        body = b""
        more = True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_MCP_BODY:
                break

        replayed = False

        async def replay() -> Message:
            # The body goes out once; after that the real channel answers, which waits until the
            # client disconnects. The MCP app polls receive() for http.disconnect, so a replay
            # that returned empty requests forever would spin the event loop and freeze the app.
            nonlocal body, replayed
            if replayed:
                return await receive()
            replayed = True
            chunk, body = body, b""
            return {"type": "http.request", "body": chunk, "more_body": False}

        if len(body) > MAX_MCP_BODY:
            return AuthScope.WRITE_DESTRUCTIVE, replay
        try:
            payload = json.loads(body or b"null")
        except ValueError:
            return AuthScope.READ, replay  # the MCP app rejects malformed JSON itself
        calls = payload if isinstance(payload, list) else [payload]
        need = AuthScope.READ
        read_only = await self._read_only_tools()
        for call in calls:
            if isinstance(call, dict) and call.get("method") == "tools/call":
                params = call.get("params")
                name = params.get("name") if isinstance(params, dict) else None
                if name not in read_only:
                    need = max(need, AuthScope.WRITE_ADDITIVE)
        return need, replay

    async def _read_only_tools(self) -> set[str]:
        if self._mcp_read_only is None:
            listed = await self._mcp_tools().list_tools()
            self._mcp_read_only = {
                t.name for t in listed if t.annotations is not None and t.annotations.read_only_hint
            }
        return self._mcp_read_only

    def _log_denied(self, scope: Scope, method: str, path: str, reason: str) -> None:
        client = scope.get("client")
        # Never headers, cookies, query strings or bodies: only who, what and why.
        log.warning(
            "auth_denied enforce=%s method=%s path=%s client=%s proxied=%s reason=%s",
            self._settings.auth_enforce,
            method,
            path,
            client[0] if client else "-",
            has_proxy_headers(Headers(scope=scope)),
            reason,
        )
