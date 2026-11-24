"""Library client that scripts the public library website login.

Undocumented and fragile by nature (see the library design spec, "Spike result").
Credentials must never reach logs, exception text or URLs.
"""

import re
from datetime import date
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

import httpx

from homeserver.sources.library.client import (
    LibraryAuthError,
    LibrarySnapshot,
    Loan,
    Reservation,
)

SITE = "https://www.aalborgbibliotekerne.dk"
LOGIN_HOST = "login.bib.dk"
AGENCY = "785100"
DEFAULT_FBS_BASE = "https://fbs-openplatform.dbc.dk"
USER_AGENT = "homeserver (personal use)"
READY_STATES = {"ready", "readyforpickup", "ready_for_pickup"}

_USER_TOKEN = re.compile(r"""setToken\(\s*["']user["']\s*,\s*["']([^"']+)["']\s*\)""")
_FBS_BASE = re.compile(r"""data-fbs-base-url\s*=\s*["']([^"']+)["']""")


class _LoginFormParser(HTMLParser):
    """Collects the action and input fields of form#borchk-login-form."""

    def __init__(self) -> None:
        super().__init__()
        self.found = False
        self.action = ""
        self.fields: dict[str, str] = {}
        self._inside = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "form" and a.get("id") == "borchk-login-form":
            self.found = True
            self._inside = True
            self.action = a.get("action") or ""
        elif tag == "input" and self._inside and a.get("name"):
            self.fields[a["name"] or ""] = a.get("value") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._inside = False


class WebsiteLibraryClient:
    def __init__(
        self,
        card: str,
        pin: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._card = card
        self._pin = pin
        self._transport = transport

    async def fetch(self) -> LibrarySnapshot:
        async with httpx.AsyncClient(
            transport=self._transport,
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            headers={"User-Agent": USER_AGENT},
        ) as http:
            await self._login(http)
            token = await self._user_token(http)
            base = await self._fbs_base(http)
            auth = {"Authorization": f"Bearer {token}"}
            loans = await _get_json(
                http, f"{base}/external/{AGENCY}/patrons/patronid/loans/v2", auth
            )
            reservations = await _get_json(
                http, f"{base}/external/v1/{AGENCY}/patrons/patronid/reservations/v2", auth
            )
        return LibrarySnapshot(
            loans=[_loan(item) for item in loans],
            reservations=[_reservation(item) for item in reservations],
        )

    async def _login(self, http: httpx.AsyncClient) -> None:
        page = await http.get(f"{SITE}/login")
        if page.url.host != LOGIN_HOST:
            raise RuntimeError("login page not reached")
        parser = _LoginFormParser()
        parser.feed(page.text)
        if not parser.found or not parser.action:
            raise RuntimeError("login form not found")
        data = dict(parser.fields)
        data["loginBibDkUserId"] = self._card
        data["pincode"] = self._pin
        # Exactly one attempt: a wrong PIN must never be retried.
        result = await http.post(urljoin(str(page.url), parser.action), data=data)
        if result.url.host == LOGIN_HOST:
            raise LibraryAuthError("library login failed")

    async def _user_token(self, http: httpx.AsyncClient) -> str:
        response = await http.get(f"{SITE}/dpl-react/user-tokens")
        match = _USER_TOKEN.search(response.text) if response.is_success else None
        if match is None:
            raise LibraryAuthError("library user token not found")
        return match.group(1)

    async def _fbs_base(self, http: httpx.AsyncClient) -> str:
        response = await http.get(f"{SITE}/user/me/loans")
        match = _FBS_BASE.search(response.text) if response.is_success else None
        return match.group(1).rstrip("/") if match else DEFAULT_FBS_BASE


async def _get_json(http: httpx.AsyncClient, url: str, headers: dict[str, str]) -> list[Any]:
    response = await http.get(url, headers=headers)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list):
        raise RuntimeError("unexpected library response")
    return data


def _loan(item: dict[str, Any]) -> Loan:
    d = item["loanDetails"]
    return Loan(
        id=str(d["loanId"]),
        title=str(d["recordId"]),
        due=date.fromisoformat(d["dueDate"]),
    )


def _reservation(item: dict[str, Any]) -> Reservation:
    deadline = item.get("pickupDeadline")
    state = str(item.get("state", "")).lower()
    ready = deadline is not None or state in READY_STATES
    return Reservation(
        id=str(item["reservationId"]),
        title=str(item["recordId"]),
        state="ready" if ready else "waiting",
        pickup_by=date.fromisoformat(deadline) if deadline else None,
    )
