from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.letterboxd.client import LetterboxdFetchError
from homeserver.sources.letterboxd.watchlist import (
    WatchlistFilm,
    WatchlistSource,
    fetch_watchlist,
)

BASE = "https://letterboxd.com/film_fan/watchlist/"
T1 = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)


def page(names: list[str], total: int, next_page: int | None = None) -> str:
    items = "".join(
        f'<li class="griditem"><div data-item-name="{n}" data-item-link="/film/f{i}/"></div></li>'
        for i, n in enumerate(names)
    )
    older = (
        f'<a class="next" href="/film_fan/watchlist/page/{next_page}/">Older</a>'
        if next_page
        else ""
    )
    return f'<div data-num-entries="{total}"><ul>{items}</ul>{older}</div>'


async def nap(_: float) -> None:
    return None


async def read(username: str = "film_fan") -> list[WatchlistFilm]:
    async with httpx.AsyncClient() as client:
        return await fetch_watchlist(client, username, sleep=nap)


async def test_follows_pages_and_parses_names() -> None:
    with respx.mock:
        respx.get(BASE).respond(text=page(["Alien (1979)", "Am&eacute;lie (2001)"], 3, 2))
        respx.get(BASE + "page/2/").respond(text=page(["Untitled"], 3))
        films = await read()
    assert [(f.title, f.year) for f in films] == [
        ("Alien", 1979),
        ("Amélie", 2001),
        ("Untitled", None),
    ]
    assert films[0].link == "https://letterboxd.com/film/f0/"


@pytest.mark.parametrize("body", [page(["Alien (1979)"], 2), "<html>changed markup</html>"])
async def test_incomplete_or_unknown_page_is_an_error(body: str) -> None:
    with respx.mock:
        respx.get(BASE).respond(text=body)
        with pytest.raises(LetterboxdFetchError):
            await read()


async def test_blocked_request_is_an_error() -> None:
    with respx.mock:
        respx.get(BASE).respond(403)
        with pytest.raises(LetterboxdFetchError, match="403"):
            await read()


async def test_bad_username_makes_no_request() -> None:
    with respx.mock, pytest.raises(LetterboxdFetchError):
        await read("../x")


class Fake:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False
        self.now = T1
        self.synced: datetime | None = None
        self.added: dict[str, datetime] = {}
        self.source = WatchlistSource(
            "film_fan",
            read_state=lambda: (self.synced, self.added),
            fetch_films=self.films,
            now=lambda: self.now,
        )

    async def films(self, _: str) -> list[WatchlistFilm]:
        self.calls += 1
        if self.fail:
            raise LetterboxdFetchError("blocked")
        return [WatchlistFilm("Alien", 1979, "https://letterboxd.com/film/alien/")]


async def test_records_keep_the_first_added_time() -> None:
    fake = Fake()
    first = T1 - timedelta(days=30)
    external_id = (await fake.source.fetch())[0].external_id
    fake.added = {external_id: first}
    fake.now = T1 + timedelta(days=2)
    film, marker = await fake.source.fetch()
    assert (film.source, film.kind, film.observed_at) == ("letterboxd", "film_watchlist", first)
    assert (marker.kind, marker.observed_at, marker.payload) == (
        "watchlist_sync",
        fake.now,
        {"count": 1},
    )


async def test_fetches_once_a_day_even_across_restarts() -> None:
    fake = Fake()
    fake.synced = T1 - timedelta(hours=23)
    assert await fake.source.fetch() == []
    fake.synced = T1 - timedelta(hours=25)
    assert await fake.source.fetch() != []
    assert fake.calls == 1


async def test_failure_is_not_retried_within_a_day_and_stays_visible() -> None:
    fake = Fake()
    fake.fail = True
    with pytest.raises(LetterboxdFetchError):
        await fake.source.fetch()
    fake.now = T1 + timedelta(hours=6)
    assert await fake.source.fetch() == []
    assert fake.source.partial_error == "blocked"
    assert fake.calls == 1


def test_registered_with_a_letterboxd_user() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://unused/unused",
        home_lat=0,
        home_lon=0,
        letterboxd_user="film_fan",
    )
    registry = default_registry(settings, lambda: None)  # type: ignore[arg-type,return-value]
    assert "letterboxd_watchlist" in [s.name for s in registry.all()]
