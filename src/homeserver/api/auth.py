"""Browser sign-in with Google (OIDC authorization code + PKCE) and the session endpoints.

No passwords exist in the hub: Google (with the owner's MFA/passkey) proves who is signing in and
only the configured owner is let in. The ID token is read from the token endpoint over TLS (the
OIDC spec allows skipping the signature check then) and its issuer, audience, expiry, nonce and
subject are still validated. Sessions: docs/superpowers/specs/2026-11-26-remote-access-design.md.
"""

import base64
import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from homeserver.core import sessions, tokens
from homeserver.core.auth import SCOPE_LABELS, AuthScope, Principal, client_key
from homeserver.core.auth_events import AuthEventRecorder
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.core.ratelimit import FailureLimiter

router = APIRouter(prefix="/auth")
log = logging.getLogger("homeserver.auth")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - public endpoint, not a secret
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
FLOW_TTL = timedelta(minutes=10)
MAX_PENDING_FLOWS = 20
TIMEOUT_SECONDS = 10.0


def _record(request: Request, event: str, *, reason: str | None = None) -> None:
    open_repo = request.app.state.open_repo
    recorder = AuthEventRecorder(lambda: open_repo)
    recorder.record(request.app.state.clock.now(), event, client_key(request.scope), reason=reason)


def _configured(settings: Settings) -> bool:
    return (
        settings.google_client_id is not None
        and settings.google_client_secret is not None
        and settings.auth_redirect_uri is not None
        and bool(settings.owner_sub or settings.owner_email_list)
    )


def _flows(request: Request) -> dict[str, tuple[str, str, datetime]]:
    # state -> (nonce, PKCE verifier, born). In memory: a restart mid sign-in just starts over.
    if not hasattr(request.app.state, "auth_flows"):
        request.app.state.auth_flows = {}
    flows: dict[str, tuple[str, str, datetime]] = request.app.state.auth_flows
    return flows


def _page(message: str, status: int) -> HTMLResponse:
    safe = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return HTMLResponse(
        f'<!doctype html><title>Sign in</title><p>{safe}</p><p><a href="/">Back</a></p>',
        status_code=status,
    )


def _claims(id_token: str) -> dict[str, Any]:
    payload = id_token.split(".")[1]
    padded = payload + "=" * (-len(payload) % 4)
    data = json.loads(base64.urlsafe_b64decode(padded))
    if not isinstance(data, dict):
        raise ValueError("claims are not an object")
    return data


def _is_owner(settings: Settings, claims: dict[str, Any]) -> bool:
    if settings.owner_sub:
        return claims.get("sub") == settings.owner_sub
    email = claims.get("email")
    return (
        claims.get("email_verified") is True
        and isinstance(email, str)
        and email.lower() in settings.owner_email_list
    )


def _validate(settings: Settings, claims: dict[str, Any], nonce: str, now: datetime) -> str | None:
    """A reason when the ID token must be refused, else None."""
    exp = claims.get("exp")
    if claims.get("iss") not in ISSUERS:
        return "wrong issuer"
    if claims.get("aud") != settings.google_client_id:
        return "wrong audience"
    if not isinstance(exp, int | float) or exp <= now.timestamp():
        return "expired id token"
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        return "wrong nonce"
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        return "no subject"
    if not _is_owner(settings, claims):
        return "not the owner"
    return None


@router.get("/session")
def session_info(request: Request) -> JSONResponse:
    principal: Principal | None = request.scope.get("homeserver_principal")
    settings: Settings = request.app.state.settings
    body = {
        "authenticated": principal is not None,
        "via": principal.kind if principal else None,
        "user": principal.name if principal and principal.kind == "session" else None,
        "can_sign_in": _configured(settings),
        "enforced": settings.auth_enforce,
    }
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


@router.get("/login")
def login(request: Request) -> RedirectResponse:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    if not _configured(settings):
        raise HTTPException(status_code=503, detail="sign-in is not configured")
    now = clock.now()
    flows = _flows(request)
    for key in [k for k, (_, _, born) in flows.items() if now - born > FLOW_TTL]:
        del flows[key]
    if len(flows) >= MAX_PENDING_FLOWS:
        raise HTTPException(status_code=429, detail="too many sign-ins in progress")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    flows[state] = (nonce, verifier, now)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.auth_redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge.decode(),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    return RedirectResponse(f"{AUTH_URL}?{query}", status_code=303)


@router.get("/callback")
async def callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> Response:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    limiter: FailureLimiter = request.app.state.auth_limiter
    client = client_key(request.scope)
    now = clock.now()
    if not _configured(settings):
        return _page("Sign-in is not configured.", 503)
    wait = limiter.locked_for(client, now)
    if wait is not None:
        log.warning("auth_rate_limited client=%s", client)
        _record(request, "rate_limited")
        return _page("Too many failed attempts. Try again later.", 429)

    def fail(reason: str, status: int = 400) -> HTMLResponse:
        limiter.record_failure(client, now)
        log.warning("auth_login_failed client=%s reason=%s", client, reason)
        _record(request, "login_failed", reason=reason)
        return _page("Sign-in failed.", status)

    flow = _flows(request).pop(state, None) if state else None
    if flow is None or now - flow[2] > FLOW_TTL:
        return fail("unknown or expired state")
    if error is not None or not code:
        return fail("refused or no code")
    nonce, verifier, _ = flow
    secret = (
        settings.google_client_secret.get_secret_value() if settings.google_client_secret else ""
    )
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as http:
            response = await http.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": secret,
                    "redirect_uri": settings.auth_redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": verifier,
                },
            )
        body = response.json()
        claims = _claims(body["id_token"]) if response.status_code == 200 else {}
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return fail("token exchange failed", 502)
    if response.status_code != 200:
        return fail("token endpoint refused the code", 502)
    reason = _validate(settings, claims, nonce, now)
    if reason is not None:
        return fail(reason, 403)

    value, session_hash = sessions.new_cookie_value()
    email = claims.get("email")
    with request.app.state.open_repo() as repo:
        repo.create_auth_session(
            session_hash=session_hash,
            subject=claims["sub"],
            email=email if isinstance(email, str) else None,
            now=now,
            expires_at=now + sessions.ABSOLUTE_LIFETIME,
        )
        repo.session.commit()
    limiter.reset(client)
    # The subject is an identifier, not a secret: logged so the owner can pin HOMESERVER_OWNER_SUB.
    log.info("auth_login_ok client=%s sub=%s", client, claims["sub"])
    _record(request, "login_ok")
    redirect = RedirectResponse("/", status_code=303)
    redirect.set_cookie(
        sessions.COOKIE,
        value,
        max_age=int(sessions.ABSOLUTE_LIFETIME.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return redirect


def _require_session(request: Request, *, write: bool = True) -> Principal:
    principal: Principal | None = request.scope.get("homeserver_principal")
    if principal is None or principal.kind != "session" or principal.session_id is None:
        raise HTTPException(status_code=401, detail="no browser session")
    if write and request.headers.get(sessions.CSRF_HEADER) != sessions.CSRF_VALUE:
        raise HTTPException(status_code=403, detail="missing CSRF header")
    return principal


def _signed_out() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(sessions.COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


@router.post("/logout")
def logout(request: Request) -> Response:
    principal = _require_session(request)
    clock: Clock = request.app.state.clock
    with request.app.state.open_repo() as repo:
        repo.revoke_auth_session(str(principal.session_id), clock.now())
        repo.session.commit()
    log.info("auth_logout client=%s", client_key(request.scope))
    _record(request, "logout")
    return _signed_out()


@router.post("/logout-all")
def logout_all(request: Request) -> Response:
    _require_session(request)
    clock: Clock = request.app.state.clock
    with request.app.state.open_repo() as repo:
        count = repo.revoke_all_auth_sessions(clock.now())
        repo.session.commit()
    log.info("auth_logout_all client=%s sessions=%d", client_key(request.scope), count)
    _record(request, "logout_all")
    return _signed_out()


SESSION_REF_LENGTH = 12


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


@router.get("/tokens")
def list_tokens(request: Request) -> JSONResponse:
    """Machine tokens for the Access page: names, scopes and use, never a secret or hash."""
    _require_session(request, write=False)
    now = request.app.state.clock.now()
    with request.app.state.open_repo() as repo:
        rows = repo.list_api_tokens()
    tokens = [
        {
            "id": row.id,
            "name": row.name,
            "scope": row.scope,
            "created_at": _iso(row.created_at),
            "expires_at": _iso(row.expires_at),
            "last_used_at": _iso(row.last_used_at),
            "revoked_at": _iso(row.revoked_at),
            "active": row.revoked_at is None and (row.expires_at is None or row.expires_at > now),
        }
        for row in rows
    ]
    return JSONResponse({"tokens": tokens}, headers={"Cache-Control": "no-store"})


@router.delete("/tokens/{token_id}")
def revoke_token(token_id: str, request: Request) -> Response:
    _require_session(request)
    clock: Clock = request.app.state.clock
    with request.app.state.open_repo() as repo:
        revoked = repo.revoke_api_token(token_id, clock.now())
        repo.session.commit()
    if not revoked:
        raise HTTPException(status_code=404, detail="no active token with that id")
    log.info("auth_token_revoked client=%s", client_key(request.scope))
    _record(request, "token_revoked")
    return Response(status_code=204)


FEED_LABEL = SCOPE_LABELS[AuthScope.FEED_READ]


@router.get("/feed")
def feed_settings(request: Request) -> JSONResponse:
    """Which event kinds the calendar feed carries (set by the FEED_* settings, shown read-only)."""
    _require_session(request, write=False)
    settings: Settings = request.app.state.settings
    return JSONResponse(
        {
            "birthdays": settings.feed_include_birthdays,
            "goals": settings.feed_include_goals,
            "library": settings.feed_include_library,
            "titles": settings.feed_include_titles,
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/feed-token")
def create_feed_token(request: Request) -> JSONResponse:
    """Make the one calendar-feed token (rotating: any earlier one is revoked). Shown only now."""
    _require_session(request)
    now = request.app.state.clock.now()
    new = tokens.generate()
    with request.app.state.open_repo() as repo:
        for row in repo.list_api_tokens():
            if row.scope == FEED_LABEL and row.revoked_at is None:
                repo.revoke_api_token(row.id, now)
        repo.create_api_token(
            token_id=new.token_id,
            name=f"calendar-feed-{new.token_id}",
            scope=FEED_LABEL,
            secret_hash=new.secret_hash,
            created_at=now,
            expires_at=tokens.expiry(now, tokens.MAX_LIFETIME),
        )
        repo.session.commit()
    log.info("auth_feed_token_created client=%s", client_key(request.scope))
    _record(request, "feed_token_created")
    return JSONResponse(
        {
            "token": new.token,
            "path": f"/feed/calendar.ics?token={new.token}",
            "podcast_path": f"/brief/feed.xml?token={new.token}",
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/sessions")
def list_sessions(request: Request) -> JSONResponse:
    """Active browser sessions. `ref` is a short prefix of the stored hash, enough to revoke one."""
    principal = _require_session(request, write=False)
    now = request.app.state.clock.now()
    with request.app.state.open_repo() as repo:
        rows = repo.list_auth_sessions(now)
    body = [
        {
            "ref": row.id[:SESSION_REF_LENGTH],
            "email": row.email,
            "created_at": _iso(row.created_at),
            "last_seen_at": _iso(row.last_seen_at),
            "expires_at": _iso(row.expires_at),
            "current": row.id == principal.session_id,
        }
        for row in rows
    ]
    return JSONResponse({"sessions": body}, headers={"Cache-Control": "no-store"})


@router.delete("/sessions/{ref}")
def revoke_session(ref: str, request: Request) -> Response:
    _require_session(request)
    clock: Clock = request.app.state.clock
    if len(ref) != SESSION_REF_LENGTH:
        raise HTTPException(status_code=404, detail="no active session with that reference")
    with request.app.state.open_repo() as repo:
        revoked = repo.revoke_auth_session_ref(ref, clock.now())
        repo.session.commit()
    if not revoked:
        raise HTTPException(status_code=404, detail="no active session with that reference")
    log.info("auth_session_revoked client=%s", client_key(request.scope))
    _record(request, "session_revoked")
    return Response(status_code=204)
