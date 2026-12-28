import json
import logging
from datetime import date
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
        loans: str | None = None,
        titles: dict[str, str] | None = None,
        authors: dict[str, str] | None = None,
        title_status: int = 200,
    ) -> None:
        self.login = login
        self.login_ok = login_ok
        self.tokens = tokens
        self.reservations = reservations
        self.loans = loans
        self.titles = titles or {}
        self.authors = authors or {}
        self.title_status = title_status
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
            return httpx.Response(200, text=self.loans or _fx("loans.json"))
        if host == "fbs.example.test" and path.endswith("/reservations/v2"):
            return httpx.Response(200, text=self.reservations or _fx("reservations.json"))
        if host == "fbi-api.dbc.dk" and path.endswith("/graphql"):
            assert request.headers["authorization"] == "Bearer fake-library-token"
            if self.title_status != 200:
                return httpx.Response(self.title_status)
            faust = json.loads(request.content)["variables"]["faust"]
            if faust not in self.titles:
                return httpx.Response(200, json={"data": {"manifestation": None}})
            full = [self.titles[faust]]
            manifestation: dict[str, object] = {"titles": {"full": full}}
            if faust in self.authors:
                manifestation["creators"] = [{"display": self.authors[faust]}]
            return httpx.Response(200, json={"data": {"manifestation": manifestation}})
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


TITLES = {
    "900000001": "Book One",
    "900000002": "Book Two",
    "900000003": "Book Three",
    "900000004": "Book Four",
}


def _lookups(site: Site) -> list[httpx.Request]:
    return [r for r in site.requests if r.url.host == "fbi-api.dbc.dk"]


async def test_titles_resolved_for_loans_and_reservations() -> None:
    site = Site(titles=TITLES)
    snap = await site.client().fetch()
    assert [loan.title for loan in snap.loans] == ["Book One", "Book Two"]
    assert [r.title for r in snap.reservations] == ["Book Three", "Book Four"]
    assert len(_lookups(site)) == 4


async def test_one_lookup_per_distinct_record_id() -> None:
    reservations = (
        '[{"reservationId": 3, "recordId": "900000001", "state": "x", "pickupDeadline": null}]'
    )
    site = Site(titles=TITLES, reservations=reservations)
    snap = await site.client().fetch()
    assert snap.reservations[0].title == "Book One"
    assert len(_lookups(site)) == 2


async def test_failed_lookup_falls_back_to_record_id() -> None:
    snap = await Site(titles={"900000001": "Book One"}).client().fetch()
    assert [loan.title for loan in snap.loans] == ["Book One", "900000002"]


async def test_http_error_on_lookup_does_not_fail_the_fetch() -> None:
    snap = await Site(title_status=500).client().fetch()
    assert [loan.title for loan in snap.loans] == ["900000001", "900000002"]
    assert [loan.due.isoformat() for loan in snap.loans] == ["2026-11-29", "2026-11-20"]


async def test_lookups_are_capped_at_fifty() -> None:
    many = json.dumps(
        [
            {"reservationId": 5000 + i, "recordId": str(800000000 + i), "state": "x"}
            for i in range(80)
        ]
    )
    site = Site(reservations=many)
    snap = await site.client().fetch()
    assert len(_lookups(site)) == 50
    assert len(snap.reservations) == 80
    assert snap.reservations[79].title == "800000079"


async def test_lookup_without_library_token_uses_record_ids() -> None:
    site = Site(tokens="user_tokens_no_library.js", titles=TITLES)
    snap = await site.client().fetch()
    assert not _lookups(site)
    assert snap.loans[0].title == "900000001"


INTERLIBRARY_LOAN = json.dumps(
    [
        {
            "loanDetails": {
                "loanId": 1003,
                "recordId": "990007594330305765",
                "dueDate": "2026-12-21",
                "loanType": "interLibraryLoan",
                "ilBibliographicRecord": {"title": "Man's search for meaning"},
            }
        },
        {
            "loanDetails": {
                "loanId": 1004,
                "recordId": "900000001",
                "dueDate": "2026-11-29",
                "loanType": "loan",
            }
        },
    ]
)


async def test_interlibrary_loan_uses_title_from_the_loan_itself() -> None:
    site = Site(titles=TITLES, loans=INTERLIBRARY_LOAN)
    snap = await site.client().fetch()
    assert [loan.title for loan in snap.loans] == ["Man's search for meaning", "Book One"]
    looked_up = [json.loads(r.content)["variables"]["faust"] for r in _lookups(site)]
    assert "990007594330305765" not in looked_up  # no pointless catalogue lookup for it


async def test_interlibrary_loan_without_title_falls_back_to_record_id() -> None:
    loans = json.dumps(
        [
            {
                "loanDetails": {
                    "loanId": 1005,
                    "recordId": "990000000000305765",
                    "dueDate": "2026-12-21",
                    "ilBibliographicRecord": {"title": "  "},
                }
            }
        ]
    )
    snap = await Site(loans=loans).client().fetch()
    assert [loan.title for loan in snap.loans] == ["990000000000305765"]


async def test_loan_and_reservation_details_are_captured() -> None:
    snap = await Site().client().fetch()
    one, two = snap.loans
    assert (one.loan_date, one.renewable, one.renewal_reasons, one.loan_type) == (
        date(2026, 11, 1),
        True,
        [],
        None,
    )
    assert (two.renewable, two.renewal_reasons) == (False, ["deniedReserved"])
    ready, waiting = snap.reservations
    assert (ready.number_in_queue, ready.pickup_branch, ready.reserved_on) == (
        0,
        "FAKE",
        date(2026, 11, 10),
    )
    assert (waiting.number_in_queue, waiting.reserved_on) == (3, date(2026, 11, 12))


async def test_missing_details_stay_none() -> None:
    loans = json.dumps([{"loanDetails": {"loanId": 1, "recordId": "9", "dueDate": "2026-12-01"}}])
    reservations = json.dumps([{"reservationId": 2, "recordId": "9", "state": "reserved"}])
    snap = await Site(loans=loans, reservations=reservations).client().fetch()
    loan = snap.loans[0]
    assert (loan.loan_date, loan.renewable, loan.renewal_reasons, loan.loan_type, loan.author) == (
        None,
        None,
        None,
        None,
        None,
    )
    r = snap.reservations[0]
    assert (r.number_in_queue, r.pickup_branch, r.reserved_on) == (None, None, None)


async def test_interlibrary_loan_type_and_author_from_own_record() -> None:
    loans = json.dumps(
        [
            {
                "loanDetails": {
                    "loanId": 1003,
                    "recordId": "990007594330305765",
                    "dueDate": "2026-12-21",
                    "loanType": "interLibraryLoan",
                    "ilBibliographicRecord": {"title": "Fjern", "author": "Fjern Forfatter"},
                }
            },
            {
                "loanDetails": {
                    "loanId": 1004,
                    "recordId": "900000001",
                    "dueDate": "2026-11-29",
                    "loanType": "loan",
                }
            },
        ]
    )
    snap = (
        await Site(titles=TITLES, authors={"900000001": "Kat Author"}, loans=loans).client().fetch()
    )
    far, near = snap.loans
    assert (far.loan_type, far.title, far.author) == ("interlibrary", "Fjern", "Fjern Forfatter")
    assert (near.loan_type, near.title, near.author) == ("loan", "Book One", "Kat Author")


class RenewSite(Site):
    """Site that also answers the renewal POST."""

    def __init__(self, answer: str, *, reread_status: int = 200) -> None:
        super().__init__()
        self.answer = answer
        self.reread_status = reread_status
        self.renewals: list[object] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/loans/renew/v2"):
            assert request.method == "POST"
            assert request.headers["authorization"] == "Bearer fake-user-token"
            self.renewals.append(json.loads(request.content))
            return httpx.Response(200, text=self.answer)
        if request.url.path.endswith("/loans/v2") and self.reread_status != 200:
            return httpx.Response(self.reread_status)
        return super().__call__(request)


RENEWED = (
    '[{"loanDetails": {"loanId": 1001, "recordId": "900000001", "dueDate": "2026-12-27"},'
    ' "renewalStatus": ["renewed"]}]'
)


async def test_renew_posts_one_loan_id_and_rereads() -> None:
    site = RenewSite(RENEWED)
    outcome = await site.client().renew("1001")
    assert site.renewals == [[1001]]
    assert (outcome.statuses, outcome.due) == (["renewed"], date(2026, 12, 27))
    assert outcome.snapshot is not None and outcome.snapshot.loans


async def test_renew_keeps_the_answer_when_the_reread_fails() -> None:
    outcome = await RenewSite(RENEWED, reread_status=500).client().renew("1001")
    assert outcome.statuses == ["renewed"]
    assert outcome.snapshot is None


async def test_renew_without_an_answer_for_the_loan_raises() -> None:
    with pytest.raises(RuntimeError, match="unexpected library response"):
        await RenewSite("[]").client().renew("1001")
