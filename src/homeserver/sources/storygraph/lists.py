"""Fetch and parse the owner's StoryGraph list pages with the long-lived session cookie.

No login form and no export (every export emails the owner). If Cloudflare challenges a request
the client stops and reports it; it never tries to get around it.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser

import httpx

BASE_URL = "https://app.thestorygraph.com"
COOKIE_NAME = "remember_user_token"
# StoryGraph path -> read_status stored on the record (matches the CSV importer's values).
LISTS = (("currently-reading", "currently-reading"), ("books-read", "read"))
MAX_PAGES = 30
TIMEOUT_SECONDS = 20.0
USER_AGENT = "Mozilla/5.0 (HomeServer personal hub)"
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,60}$")
_BOOK_HREF = re.compile(r"^/books/([A-Za-z0-9-]+)")
_RATING_RE = re.compile(r"(\d(?:\.\d+)?)\s*(?:out of 5\s*)?stars?", re.I)
_PLAIN_NUMBER = re.compile(r"^\d(?:\.\d{1,2})?$")
_REVIEW_LINKS = {"see review", "edit review", "your review"}
_FINISHED_RE = re.compile(r"(?:finished|read)(?:\s+on)?\s+([A-Za-z0-9 ,]{6,24}\d{4})", re.I)
_DATE_FORMATS = ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y")

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class StoryGraphAuthError(Exception):
    """The session cookie was rejected (redirected to sign-in)."""


class StoryGraphFetchError(Exception):
    """A list page could not be fetched or understood."""


@dataclass
class ListedBook:
    book_id: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    rating: float | None = None
    finished: date | None = None
    status: str = ""


def _parse_date(text: str) -> date | None:
    cleaned = " ".join(text.replace(",", ", ").split()).replace(" ,", ",")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


class _PaneParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.books: list[ListedBook] = []
        self._current: ListedBook | None = None
        self._depth = 0
        self._text: list[str] = []
        self._candidate: float | None = None  # a bare number seen just before a review link
        self._link: str | None = None  # "title" | "author" while inside such an <a>
        self._link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        classes = a.get("class", "").split()
        if tag == "div":
            if self._current is None and "book-pane" in classes:
                self._current = ListedBook(book_id=a.get("data-book-id", ""))
                self._depth = 1
                self._text = []
                return
            if self._current is not None:
                self._depth += 1
        if self._current is None:
            return
        if "star-rating" in classes and self._current.rating is None:
            m = _RATING_RE.search(a.get("aria-label", "") + " " + a.get("title", ""))
            if m and 0 < float(m.group(1)) <= 5:
                self._current.rating = float(m.group(1))
        if tag == "a":
            href = a.get("href", "")
            m = _BOOK_HREF.match(href)
            if m:
                self._link = "title"
                if not self._current.book_id:
                    self._current.book_id = m.group(1)
            elif href.startswith("/authors/"):
                self._link = "author"
            self._link_text = []

    def handle_endtag(self, tag: str) -> None:
        if self._current is None:
            return
        if tag == "a" and self._link is not None:
            text = " ".join("".join(self._link_text).split())
            if text:
                if self._link == "title" and not self._current.title:
                    self._current.title = text
                elif self._link == "author" and text not in self._current.authors:
                    self._current.authors.append(text)
            self._link = None
        if tag == "div":
            self._depth -= 1
            if self._depth == 0:
                self._finish()

    def handle_data(self, data: str) -> None:
        if self._current is None:
            return
        self._text.append(data)
        self._note_rating(data.strip())
        if self._link is not None:
            self._link_text.append(data)

    def _note_rating(self, text: str) -> None:
        """The live page shows a rating as a bare number (5.0) right before "See review"."""
        if not text:
            return
        if text.casefold() in _REVIEW_LINKS:
            if self._candidate is not None and self._current is not None:
                if self._current.rating is None and 0 < self._candidate <= 5:
                    self._current.rating = self._candidate
            self._candidate = None
        elif _PLAIN_NUMBER.match(text):
            self._candidate = float(text)
        else:
            self._candidate = None

    def _finish(self) -> None:
        book = self._current
        self._current = None
        if book is None or not book.book_id or not book.title:
            return
        m = _FINISHED_RE.search(" ".join(" ".join(self._text).split()))
        if m:
            book.finished = _parse_date(m.group(1))
        self.books.append(book)


def parse_list_page(text: str) -> list[ListedBook]:
    """The books on one list page; panes without an id or title are skipped."""
    parser = _PaneParser()
    parser.feed(text)
    parser.close()
    return parser.books


class StoryGraphClient:
    """Reads the currently-reading and books-read lists (to-read is not used by any query)."""

    def __init__(self, cookie: str, username: str, http: httpx.AsyncClient) -> None:
        if not _USERNAME_RE.match(username):
            raise StoryGraphFetchError("storygraph username is not valid")
        self._cookie = cookie
        self._username = username
        self._http = http

    async def _get(self, path: str, page: int) -> str:
        url = f"{BASE_URL}/{path}/{self._username}"
        try:
            response = await self._http.get(
                url,
                params={"page": page} if page > 1 else None,
                headers={
                    "User-Agent": USER_AGENT,
                    "Cookie": f"{COOKIE_NAME}={self._cookie}",
                },
                timeout=TIMEOUT_SECONDS,
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            raise StoryGraphFetchError(f"storygraph request failed: {type(exc).__name__}") from None
        if response.status_code in (301, 302, 303, 307, 308):
            if "sign_in" in response.headers.get("location", ""):
                raise StoryGraphAuthError(
                    "storygraph cookie expired; re-paste it with "
                    "set-secret.sh HOMESERVER_STORYGRAPH_COOKIE"
                )
            raise StoryGraphFetchError("storygraph redirected unexpectedly")
        if response.headers.get("cf-mitigated") == "challenge":
            raise StoryGraphFetchError("storygraph is behind a Cloudflare challenge; stopped")
        if response.status_code != 200:
            raise StoryGraphFetchError(f"storygraph request failed: HTTP {response.status_code}")
        body = response.text
        if "/users/sign_in" in body and "book-pane" not in body:
            raise StoryGraphAuthError(
                "storygraph cookie expired; re-paste it with "
                "set-secret.sh HOMESERVER_STORYGRAPH_COOKIE"
            )
        return body

    async def fetch(self) -> list[ListedBook]:
        result: list[ListedBook] = []
        for path, status in LISTS:
            seen: set[str] = set()
            for page in range(1, MAX_PAGES + 1):
                books = [
                    b for b in parse_list_page(await self._get(path, page)) if b.book_id not in seen
                ]
                if not books:
                    break
                for book in books:
                    seen.add(book.book_id)
                    book.status = status
                    result.append(book)
        return result
