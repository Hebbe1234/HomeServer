import logging
from pathlib import Path

import httpx
import pytest

from homeserver.sources.library.client import LibraryAuthError
from homeserver.sources.library.website_client import WebsiteLibraryClient

FIXTURES = Path(__file__).parent.parent / "fixtures" / "library"
CARD = "0000000000"
PIN = "0000"


def _fx(name: str) -> str:
    return (FIXTURES / name).read_text()


class Site:
    """Fake library site; records requests and serves the fixtures."""

    def __init__(
        self,
        *,
        login: str = "login.html",
        login_ok: bool = True,
        tokens: str = "user_tokens.js",
        reservations: str | None = None,
    ) -> None:
        self.login = login
        self.login_ok = login_ok
        self.tokens = tokens
        self.reservations = reservations
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if host == "www.aalborgbibliotekerne.dk" and path == "/login":
            return httpx.Response(302, headers={"location": "https://login.bib.dk/login"})
        if host == "login.bib.dk" and path == "/login":
            return httpx.Response(200, text=_fx(self.login))
        if host == "login.bib.dk" and request.method == "POST":
            if not self.login_ok:
                return httpx.Response(200, text="<html>wrong</html>")
            return httpx.Response(
                302,
                headers={
                    "location": "https://www.aalborgbibliotekerne.dk/openid-connect/adgangsplatformen"
                },
            )
        if path == "/openid-connect/adgangsplatformen":
            return httpx.Response(200, text="ok", headers={"set-cookie": "sid=fake; Path=/"})
        if path == "/dpl-react/user-tokens":
            return httpx.Response(200, text=_fx(self.tokens))
        if path == "/user/me/loans":
            return httpx.Response(200, text=_fx("loans_page.html"))
        if host == "fbs.example.test" and path.endswith("/loans/v2"):
            assert request.headers["authorization"] == "Bearer fake-user-token"
            return httpx.Response(200, text=_fx("loans.json"))
        if host == "fbs.example.test" and path.endswith("/reservations/v2"):
            return httpx.Response(200, text=self.reservations or _fx("reservations.json"))
        return httpx.Response(404)

    def client(self) -> WebsiteLibraryClient:
        return WebsiteLibraryClient(CARD, PIN, transport=httpx.MockTransport(self))


async def test_login_success_returns_snapshot() -> None:
    site = Site()
    snap = await site.client().fetch()
    assert [(loan.id, loan.title, loan.due.isoformat()) for loan in snap.loans] == [
        ("1001", "900000001", "2026-11-29"),
        ("1002", "900000002", "2026-11-20"),
    ]
    assert [
        (r.id, r.state, r.pickup_by and r.pickup_by.isoformat()) for r in snap.reservations
    ] == [
        ("2001", "ready", "2026-12-01"),
        ("2002", "waiting", None),
    ]
    post = next(r for r in site.requests if r.method == "POST")
    body = post.content.decode()
    assert "loginBibDkUserId=0000000000" in body and "pincode=0000" in body
    assert "agency=785100" in body
    assert post.url.path == "/login/identityProviderCallback/borchk/fakehash123"


async def test_failed_login_raises_auth_error() -> None:
    with pytest.raises(LibraryAuthError) as exc:
        await Site(login_ok=False).client().fetch()
    assert CARD not in str(exc.value) and PIN not in str(exc.value)
    assert str(exc.value) == "library login failed"


async def test_missing_login_form_raises_runtime_error() -> None:
    with pytest.raises(RuntimeError, match="login form not found"):
        await Site(login="login_no_form.html").client().fetch()


async def test_missing_user_token_raises_auth_error() -> None:
    with pytest.raises(LibraryAuthError):
        await Site(tokens="user_tokens_no_user.js").client().fetch()


async def test_only_one_login_post_per_fetch() -> None:
    site = Site(login_ok=False)
    with pytest.raises(LibraryAuthError):
        await site.client().fetch()
    assert sum(r.method == "POST" for r in site.requests) == 1


async def test_credentials_never_in_error_or_log(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    site = Site(login_ok=False)
    with pytest.raises(LibraryAuthError) as exc:
        await site.client().fetch()
    text = caplog.text + repr(exc.value) + str(exc.value)
    assert CARD not in text and PIN not in text
    assert all(CARD not in str(r.url) and PIN not in str(r.url) for r in site.requests)


async def test_unknown_reservation_state_does_not_raise() -> None:
    odd = '[{"reservationId": 3, "recordId": "9", "state": "somethingNew", "pickupDeadline": null}]'
    snap = await Site(reservations=odd).client().fetch()
    assert [(r.state, r.pickup_by) for r in snap.reservations] == [("waiting", None)]


async def test_user_agent_header_sent() -> None:
    site = Site()
    await site.client().fetch()
    assert site.requests
    assert all(r.headers["user-agent"] == "homeserver (personal use)" for r in site.requests)
