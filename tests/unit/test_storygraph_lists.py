import logging
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from homeserver.sources.storygraph.lists import (
    ListedBook,
    StoryGraphAuthError,
    StoryGraphClient,
    StoryGraphFetchError,
    parse_list_page,
)
from homeserver.sources.storygraph.source import StoryGraphSource

FIX = Path(__file__).parent.parent / "fixtures" / "storygraph" / "lists"
COOKIE = "s3cr3t-cookie-value"


def html(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_parse_currently_reading() -> None:
    books = parse_list_page(html("currently-reading.html"))
    assert [b.title for b in books] == ["The Invented Lighthouse", "A Second & Third Thing"]
    assert books[0].book_id == "11111111-aaaa-bbbb-cccc-000000000001"
    assert books[0].authors == ["Ann Author", "Bo Writer"]
    assert books[0].rating is None and books[0].finished is None


def test_parse_read_page_rating_and_dates() -> None:
    books = parse_list_page(html("books-read-1.html"))
    assert books[0].rating == 4.25
    assert books[0].finished == date(2026, 3, 12)
    assert books[1].rating is None
    assert books[1].finished == date(2026, 1, 5)


LIVE_PANE = """
<div class="book-pane" data-book-id="{id}"><div class="book-pane-content">
 <h3><a href="/books/{id}">{title}</a></h3>
 <p><a href="/authors/9">Some Author</a></p>
 <span class="x">754 pages</span><span>4</span>
 <div class="md:mt-0 text-sm clear-both">{review}</div>
 <a data-method="get" href="/x"><p class="y">Finished Dec 22, 2026 <svg></svg></p></a>
</div></div>
"""
RATED = '<div class="mb-1"><svg></svg><span class="-ml-1">{r}</span><a href="/r/1">{link}</a></div>'
UNRATED = '<div class="mb-1"><a href="/r/2"><svg></svg><span class="z">Add review</span></a></div>'


def _live(title: str, review: str, book_id: str = "11111111-aaaa-bbbb-cccc-0000000000aa") -> str:
    return LIVE_PANE.format(id=book_id, title=title, review=review)


def test_rating_is_the_number_before_the_review_link() -> None:
    page = _live("Rated Book", RATED.format(r="5.0", link="See review"))
    page += _live(
        "Half", RATED.format(r="3.5", link="See review"), "22222222-aaaa-bbbb-cccc-0000000000bb"
    )
    page += _live(
        "Own", RATED.format(r="4.25", link="Edit review"), "33333333-aaaa-bbbb-cccc-0000000000cc"
    )
    books = parse_list_page(page)

    assert [b.rating for b in books] == [5.0, 3.5, 4.25]
    assert books[0].finished == date(2026, 12, 22)


def test_unrated_book_and_stray_numbers_give_no_rating() -> None:
    books = parse_list_page(_live("Unrated", UNRATED))

    assert books[0].rating is None  # the stray <span>4</span> is not followed by a review link


def test_out_of_range_number_before_review_link_is_ignored() -> None:
    books = parse_list_page(_live("Odd", RATED.format(r="7.0", link="See review")))

    assert books[0].rating is None


def test_parse_empty_page() -> None:
    assert parse_list_page(html("empty.html")) == []


def make_client(handler: httpx.MockTransport) -> StoryGraphClient:
    return StoryGraphClient(COOKIE, "someuser", httpx.AsyncClient(transport=handler))


def pages_handler(requests: list[httpx.Request]):
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        page = request.url.params.get("page", "1")
        if path == "/currently-reading/someuser":
            return httpx.Response(200, text=html("currently-reading.html"))
        if path == "/to-read/someuser":
            return httpx.Response(200, text=html("empty.html"))
        if path == "/books-read/someuser":
            name = {"1": "books-read-1.html", "2": "books-read-2.html"}.get(page, "empty.html")
            return httpx.Response(200, text=html(name))
        return httpx.Response(404)

    return handle


async def test_fetch_all_lists_with_pagination_and_cookie() -> None:
    requests: list[httpx.Request] = []
    client = make_client(httpx.MockTransport(pages_handler(requests)))
    books = await client.fetch()
    by_status = {}
    for b in books:
        by_status.setdefault(b.status, []).append(b.title)
    assert by_status["currently-reading"] == ["The Invented Lighthouse", "A Second & Third Thing"]
    assert by_status["read"] == ["Finished Story", "Unrated Story", "Older Story"]
    assert "to-read" not in by_status
    assert all(COOKIE in r.headers["cookie"] for r in requests)
    assert all("remember_user_token" in r.headers["cookie"] for r in requests)


async def test_repeated_page_stops_pagination() -> None:
    calls = {"n": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, text=html("books-read-1.html"))  # every page identical

    client = make_client(httpx.MockTransport(handle))
    books = await client.fetch()
    assert len([b for b in books if b.status == "read"]) == 2
    assert calls["n"] < 12


async def test_expired_cookie_redirect_is_auth_error() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302, headers={"location": "https://app.thestorygraph.com/users/sign_in"}
        )

    with pytest.raises(StoryGraphAuthError) as exc:
        await make_client(httpx.MockTransport(handle)).fetch()
    assert "expired" in str(exc.value)
    assert COOKIE not in str(exc.value)


async def test_sign_in_page_with_200_is_auth_error() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html("sign-in.html"))

    with pytest.raises(StoryGraphAuthError):
        await make_client(httpx.MockTransport(handle)).fetch()


async def test_cloudflare_challenge_stops_without_evasion() -> None:
    calls = {"n": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")

    with pytest.raises(StoryGraphFetchError) as exc:
        await make_client(httpx.MockTransport(handle)).fetch()
    assert "Cloudflare" in str(exc.value)
    assert calls["n"] == 1


async def test_http_error_and_network_error_have_no_secrets() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed with {COOKIE}")

    with pytest.raises(StoryGraphFetchError) as exc:
        await make_client(httpx.MockTransport(boom)).fetch()
    assert COOKIE not in str(exc.value)

    with pytest.raises(StoryGraphFetchError) as exc2:
        await make_client(httpx.MockTransport(lambda r: httpx.Response(500))).fetch()
    assert "500" in str(exc2.value)


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


async def test_source_builds_records() -> None:
    client = make_client(httpx.MockTransport(pages_handler([])))
    source = StoryGraphSource(client, [COOKIE], 360, 1440, now=lambda: NOW)
    assert (source.name, source.interval_minutes, source.max_age_minutes) == (
        "storygraph",
        360,
        1440,
    )
    records = await source.fetch()
    assert len(records) == 5
    assert all(r.source == "storygraph" and r.kind == "book" for r in records)
    read = {r.payload["title"]: r for r in records if r.payload["read_status"] == "read"}
    assert read["Finished Story"].payload["rating"] == 4.25
    assert read["Finished Story"].payload["last_date_read"] == "2026-03-12"
    assert read["Finished Story"].external_id == "22222222-aaaa-bbbb-cccc-000000000001"
    assert read["Finished Story"].observed_at == NOW


async def test_source_scrubs_cookie_from_errors(caplog: pytest.LogCaptureFixture) -> None:
    class Leaky:
        async def fetch(self):
            raise RuntimeError(f"bad {COOKIE}")

    source = StoryGraphSource(Leaky(), [COOKIE], 360, 1440, now=lambda: NOW)  # type: ignore[arg-type]
    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError) as exc:
        await source.fetch()
    assert COOKIE not in str(exc.value)
    assert exc.value.__cause__ is None


async def test_same_book_under_two_editions_yields_one_record() -> None:
    class TwoEditions:
        async def fetch(self) -> list[ListedBook]:
            return [
                ListedBook("id-a", "Monstre", ["Mathias Clasen"], None, None, "read"),
                ListedBook("id-b", "monstre ", ["Mathias Clasen"], None, None, "read"),
                ListedBook("id-c", "Monstre", ["Mathias Clasen"], None, None, "to-read"),
            ]

    source = StoryGraphSource(TwoEditions(), [COOKIE], 360, 1440, now=lambda: NOW)  # type: ignore[arg-type]
    records = await source.fetch()
    assert [(r.external_id, r.payload["read_status"]) for r in records] == [
        ("id-a", "read"),
        ("id-c", "to-read"),
    ]
