"""Library client that scripts the public library website login.

Undocumented and fragile by nature (see the library design spec, "Spike result").
Credentials must never reach logs, exception text or URLs.
"""

import logging
import re
from dataclasses import replace
from datetime import date
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

import httpx

from homeserver.sources.library.client import (
    LibraryAuthError,
    LibrarySnapshot,
    Loan,
    RenewOutcome,
    Reservation,
)

SITE = "https://www.aalborgbibliotekerne.dk"
LOGIN_HOST = "login.bib.dk"
AGENCY = "785100"
DEFAULT_FBS_BASE = "https://fbs-openplatform.dbc.dk"
USER_AGENT = "homeserver (personal use)"
FBI_URL = "https://fbi-api.dbc.dk/fbcms-vis/graphql"
MAX_TITLE_LOOKUPS = 50
TITLE_QUERY = (
    "query($faust: String!) "
    "{ manifestation(faust: $faust) { titles { full } creators { display } } }"
)
READY_STATES = {"ready", "readyforpickup", "ready_for_pickup"}

log = logging.getLogger(__name__)

_USER_TOKEN = re.compile(r"""setToken\(\s*["']user["']\s*,\s*["']([^"']+)["']\s*\)""")
_LIBRARY_TOKEN = re.compile(r"""setToken\(\s*["']library["']\s*,\s*["']([^"']+)["']\s*\)""")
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
        async with self._http() as http:
            token, library_token, base = await self._session(http)
            return await self._snapshot(http, token, library_token, base)

    async def renew(self, loan_id: str) -> RenewOutcome:
        """Renew one loan. Exactly one renewal request: an unanswered one is never repeated."""
        number = int(loan_id)
        async with self._http() as http:
            token, library_token, base = await self._session(http)
            response = await http.post(
                f"{base}/external/{AGENCY}/patrons/patronid/loans/renew/v2",
                headers={"Authorization": f"Bearer {token}"},
                json=[number],
            )
            response.raise_for_status()
            statuses, due = _renewal(response.json(), loan_id)
            try:
                snapshot = await self._snapshot(http, token, library_token, base)
            except Exception:
                # The renewal has happened; losing the re-read must not report it as failed.
                log.warning("library re-read after renewal failed")
                snapshot = None
        return RenewOutcome(statuses, due, snapshot)

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self._transport,
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            headers={"User-Agent": USER_AGENT},
        )

    async def _session(self, http: httpx.AsyncClient) -> tuple[str, str | None, str]:
        """Log in; the user token, the public library token and the data API base URL."""
        await self._login(http)
        token, library_token = await self._tokens(http)
        return token, library_token, await self._fbs_base(http)

    async def _snapshot(
        self, http: httpx.AsyncClient, token: str, library_token: str | None, base: str
    ) -> LibrarySnapshot:
        auth = {"Authorization": f"Bearer {token}"}
        loans = await _get_json(http, f"{base}/external/{AGENCY}/patrons/patronid/loans/v2", auth)
        reservations = await _get_json(
            http, f"{base}/external/v1/{AGENCY}/patrons/patronid/reservations/v2", auth
        )
        loan_list = [_loan(item) for item in loans]
        reservation_list = [_reservation(item) for item in reservations]
        # Interlibrary loans are not in the catalogue lookup but carry their own title.
        own = _own_records(loans)
        found = await _resolve_titles(
            http,
            library_token,
            [x.title for x in loan_list if x.title not in own]
            + [x.title for x in reservation_list],
        )
        meta = {**found, **own}
        return LibrarySnapshot(
            loans=[
                replace(
                    x,
                    title=meta[x.title][0] if x.title in meta else x.title,
                    author=meta[x.title][1] if x.title in meta else None,
                )
                for x in loan_list
            ],
            reservations=[
                replace(x, title=meta[x.title][0] if x.title in meta else x.title)
                for x in reservation_list
            ],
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

    async def _tokens(self, http: httpx.AsyncClient) -> tuple[str, str | None]:
        """The user token (data API) and the public library token (title lookups, may be absent)."""
        response = await http.get(f"{SITE}/dpl-react/user-tokens")
        user = _USER_TOKEN.search(response.text) if response.is_success else None
        if user is None:
            raise LibraryAuthError("library user token not found")
        library = _LIBRARY_TOKEN.search(response.text)
        return user.group(1), library.group(1) if library else None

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


async def _resolve_titles(
    http: httpx.AsyncClient, token: str | None, record_ids: list[str]
) -> dict[str, tuple[str, str | None]]:
    """(title, author) per distinct record id via the site's catalogue API (FBI GraphQL).

    Sequential, at most MAX_TITLE_LOOKUPS per fetch. Any failure leaves that id unresolved, so the
    caller falls back to the record id; a lookup problem never fails the fetch.
    """
    found: dict[str, tuple[str, str | None]] = {}
    if token is None:
        return found
    for record_id in list(dict.fromkeys(record_ids))[:MAX_TITLE_LOOKUPS]:
        try:
            response = await http.post(
                FBI_URL,
                headers={"Authorization": f"Bearer {token}"},
                json={"query": TITLE_QUERY, "variables": {"faust": record_id}},
            )
            response.raise_for_status()
            manifestation = response.json()["data"]["manifestation"]
            title = str(manifestation["titles"]["full"][0]).strip()
            creators = manifestation.get("creators") or []
            author = _clean(creators[0].get("display")) if creators else None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            log.warning("library title lookup failed for one record")
            continue
        if title:
            found[record_id] = (title, author)
    return found


def _clean(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _own_records(loans: list[dict[str, Any]]) -> dict[str, tuple[str, str | None]]:
    """(title, author) per record id for loans that carry their own record (interlibrary)."""
    own: dict[str, tuple[str, str | None]] = {}
    for item in loans:
        details = item.get("loanDetails", {})
        record = details.get("ilBibliographicRecord") or {}
        title = str(record.get("title") or "").strip()
        if title:
            own[str(details["recordId"])] = (title, _clean(record.get("author")))
    return own


def _renewal(data: Any, loan_id: str) -> tuple[list[str], date | None]:
    """(statuses, due date) for this loan from the renewal answer."""
    for item in data if isinstance(data, list) else []:
        details = item.get("loanDetails") or {}
        if str(details.get("loanId")) == loan_id:
            statuses = [str(x) for x in item.get("renewalStatus") or []]
            return statuses, _date(details.get("dueDate"))
    raise RuntimeError("unexpected library response")


def _loan(item: dict[str, Any]) -> Loan:
    d = item["loanDetails"]
    return Loan(
        id=str(d["loanId"]),
        title=str(d["recordId"]),
        due=date.fromisoformat(d["dueDate"]),
        loan_date=_date(d.get("loanDate")),
        renewable=item["isRenewable"] if isinstance(item.get("isRenewable"), bool) else None,
        renewal_reasons=(
            [str(x) for x in item["renewalStatusList"]]
            if isinstance(item.get("renewalStatusList"), list)
            else None
        ),
        loan_type=_loan_type(d),
    )


def _loan_type(details: dict[str, Any]) -> str | None:
    raw = _clean(details.get("loanType"))
    if raw is not None:
        return "interlibrary" if raw.lower().startswith("interlibrary") else "loan"
    return "interlibrary" if details.get("ilBibliographicRecord") else None


def _reservation(item: dict[str, Any]) -> Reservation:
    deadline = item.get("pickupDeadline")
    state = str(item.get("state", "")).lower()
    ready = deadline is not None or state in READY_STATES
    return Reservation(
        id=str(item["reservationId"]),
        title=str(item["recordId"]),
        state="ready" if ready else "waiting",
        pickup_by=date.fromisoformat(deadline) if deadline else None,
        number_in_queue=(
            item["numberInQueue"]
            if isinstance(item.get("numberInQueue"), int)
            and not isinstance(item.get("numberInQueue"), bool)
            else None
        ),
        pickup_branch=_clean(item.get("pickupBranch")),
        reserved_on=_date(item.get("dateOfReservation")),
    )
