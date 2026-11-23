"""One-time Google consent flow that stores a Calendar refresh token."""

import secrets
from datetime import datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository

router = APIRouter(prefix="/oauth/google")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - public endpoint, not a secret
SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
PROVIDER = "google"
STATE_TTL = timedelta(minutes=10)
MAX_PENDING_STATES = 20
TIMEOUT_SECONDS = 10.0


def _credentials(settings: Settings) -> tuple[str, str, str]:
    if (
        settings.google_client_id is None
        or settings.google_client_secret is None
        or settings.google_redirect_uri is None
    ):
        raise HTTPException(status_code=503, detail="google oauth is not configured")
    return (
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        settings.google_redirect_uri,
    )


def _pending(request: Request) -> dict[str, datetime]:
    # State values live only in this process: a restart during consent just means starting over.
    if not hasattr(request.app.state, "oauth_states"):
        request.app.state.oauth_states = {}
    states: dict[str, datetime] = request.app.state.oauth_states
    return states


def _page(message: str, status: int) -> HTMLResponse:
    safe = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return HTMLResponse(f"<!doctype html><title>Google</title><p>{safe}</p>", status_code=status)


@router.get("/start")
def start(request: Request) -> RedirectResponse:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    client_id, _, redirect_uri = _credentials(settings)
    now = clock.now()
    states = _pending(request)
    for key in [k for k, born in states.items() if now - born > STATE_TTL]:
        del states[key]
    if len(states) >= MAX_PENDING_STATES:
        raise HTTPException(status_code=429, detail="too many pending consent flows")
    state = secrets.token_urlsafe(32)
    states[state] = now
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return RedirectResponse(f"{AUTH_URL}?{query}")


@router.get("/callback")
async def callback(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    client_id, client_secret, redirect_uri = _credentials(settings)
    states = _pending(request)
    born = states.pop(state, None) if state else None
    if born is None or clock.now() - born > STATE_TTL:
        return _page("Invalid or expired state; start again at /oauth/google/start.", 400)
    if error is not None:
        return _page(f"Google refused the consent: {error[:100]}", 400)
    if not code:
        return _page("Missing authorization code.", 400)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return _page(f"Could not reach Google: {type(exc).__name__}", 502)
    if response.status_code != 200 or not isinstance(body, dict):
        # Only the short error code is shown; error_description may echo request details.
        code_text = body.get("error") if isinstance(body, dict) else None
        return _page(
            f"Google rejected the code: {code_text if isinstance(code_text, str) else 'error'}"
            f" (HTTP {response.status_code})",
            502,
        )
    refresh_token = body.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        return _page("Google returned no refresh token; start again (consent is forced).", 502)
    scope = body.get("scope")
    repo.set_oauth_token(
        PROVIDER, refresh_token, scope if isinstance(scope, str) else SCOPE, clock.now()
    )
    repo.session.commit()
    return _page("Google Calendar connected. You can close this page.", 200)
