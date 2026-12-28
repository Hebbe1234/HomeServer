"""Once-a-day sync of the owner's public Letterboxd watchlist page.

The owner has permission to automate this (2026-12-28). One request per page, an honest
User-Agent, at most one fetch a day, and no attempt to get past a block or bot challenge.
"""

import asyncio
import html
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import httpx

from homeserver.sources.base import Record
from homeserver.sources.letterboxd.client import (
    TIMEOUT_SECONDS,
    LetterboxdFetchError,
    valid_username,
)
from homeserver.sources.letterboxd.keys import watchlist_key

if TYPE_CHECKING:
    from homeserver.store.repo import Repository

SITE = "https://letterboxd.com"
USER_AGENT = "HomeServer-hub/1.0 (personal)"
PAGE_PAUSE_SECONDS = 2.0
MAX_PAGES = 50
MIN_BETWEEN_FETCHES = timedelta(hours=24)
MARKER_KIND = "watchlist_sync"

_TOTAL_RE = re.compile(r'data-num-entries="(\d+)"')
_ITEM_RE = re.compile(r'data-item-name="([^"]*)"[^>]*?data-item-link="(/film/[^"]+)"')
_NEXT_RE = re.compile(r'<a class="next" href="([^"]+)"')
_NAME_RE = re.compile(r"^(.*?)(?: \((\d{4})\))?$", re.S)


@dataclass(frozen=True)
class WatchlistFilm:
    title: str
    year: int | None
    link: str


def _parse_film(name: str, path: str) -> WatchlistFilm:
    match = _NAME_RE.match(html.unescape(name).strip())
    title, year = match.groups() if match else (name, None)  # it always matches
    return WatchlistFilm(title, int(year) if year else None, SITE + path)


async def fetch_watchlist(
    client: httpx.AsyncClient,
    username: str,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> list[WatchlistFilm]:
    """The whole public watchlist, or an error: a partial read must never replace the list."""
    if not valid_username(username):
        raise LetterboxdFetchError("letterboxd username is not valid")
    prefix = f"/{username}/watchlist/"
    path = prefix
    films: list[WatchlistFilm] = []
    total: int | None = None
    for _ in range(MAX_PAGES):
        try:
            response = await client.get(
                SITE + path, timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise LetterboxdFetchError(
                f"letterboxd watchlist failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise LetterboxdFetchError(
                f"letterboxd watchlist failed: {type(exc).__name__}"
            ) from None
        if total is None and (found := _TOTAL_RE.search(response.text)):
            total = int(found[1])
        films += [_parse_film(*item) for item in _ITEM_RE.findall(response.text)]
        older = _NEXT_RE.search(response.text)
        # Only ever follow links within this user's watchlist.
        if older is None or not older[1].startswith(prefix):
            break
        path = older[1]
        await sleep(PAGE_PAUSE_SECONDS)
    if total is None or len(films) < total:
        raise LetterboxdFetchError(f"letterboxd watchlist incomplete: {len(films)} of {total}")
    return films


State = tuple[datetime | None, dict[str, datetime]]  # last sync, first seen per stored film
FilmFetcher = Callable[[str], Awaitable[list[WatchlistFilm]]]


class WatchlistSource:
    """Stores `letterboxd`/`film_watchlist` records, the same ones the CSV import writes."""

    name = "letterboxd_watchlist"
    # Checks often, fetches at most daily: a restart must not cause an extra fetch.
    interval_minutes = 360
    max_age_minutes = 2880

    def __init__(
        self,
        username: str,
        read_state: Callable[[], State],
        fetch_films: FilmFetcher | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._username = username
        self._read_state = read_state
        self._fetch_films = fetch_films or self._fetch_with_client
        self._now = now
        self._attempted: datetime | None = None
        self._error: str | None = None
        self.partial_error: str | None = None

    async def _fetch_with_client(self, username: str) -> list[WatchlistFilm]:
        async with httpx.AsyncClient() as client:
            return await fetch_watchlist(client, username)

    async def fetch(self) -> list[Record]:
        now = self._now()
        synced, added = await asyncio.to_thread(self._read_state)
        recent = [t for t in (synced, self._attempted) if t and now - t < MIN_BETWEEN_FETCHES]
        if recent:
            self.partial_error = self._error  # a skipped run must not hide a failed fetch
            return []
        self._attempted = now
        self.partial_error = None
        try:
            films = await self._fetch_films(self._username)
        except LetterboxdFetchError as exc:
            self._error = str(exc)
            raise
        self._error = None
        records = []
        for film in films:
            key = watchlist_key(film.title, film.year)
            records.append(
                Record(
                    source="letterboxd",
                    kind="film_watchlist",
                    external_id=key,
                    payload={"title": film.title, "year": film.year, "link": film.link},
                    observed_at=added.get(key, now),
                )
            )
        marker = Record("letterboxd", MARKER_KIND, "last", {"count": len(films)}, now)
        return [*records, marker]

    def prune(self, repo: "Repository", records: list[Record]) -> None:
        """Drop films that left the list; a skipped run (no records) changes nothing."""
        if records:
            keep = {r.external_id for r in records if r.kind == "film_watchlist"}
            repo.delete_records_except("letterboxd", "film_watchlist", keep)
