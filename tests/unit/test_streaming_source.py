from datetime import UTC, date, datetime, timedelta

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.base import Record
from homeserver.sources.letterboxd.import_csv import WatchlistEntry
from homeserver.sources.streaming.client import Provider, Titles, TmdbFetchError, TmdbMovie
from homeserver.sources.streaming.source import StreamingSource

NETFLIX = Provider(8, "Netflix")
VIAPLAY = Provider(76, "Viaplay")
DRTV = Provider(620, "DRTV")
D1 = datetime(2026, 12, 4, 3, 0, tzinfo=UTC)
D2 = D1 + timedelta(days=1)
MATRIX = WatchlistEntry("The Matrix", 1999, date(2026, 1, 1), "https://boxd.it/m")
ALIEN = WatchlistEntry("Alien", 1979, date(2026, 1, 1), "https://boxd.it/a")
MOVIES = {"The Matrix": TmdbMovie(603, "The Matrix", 1999), "Alien": TmdbMovie(348, "Alien", 1979)}


class Fake:
    def __init__(self, providers: dict[int, list[Provider]]) -> None:
        self.providers = providers
        self.searches: list[str] = []
        self.failing: set[int] = set()
        self.genre_calls: list[int] = []
        self.genres_down = False

    async def genre_names(self, tmdb_id: int) -> list[str]:
        self.genre_calls.append(tmdb_id)
        if self.genres_down:
            raise TmdbFetchError("boom")
        return {603: ["Action", "Science Fiction"]}.get(tmdb_id, [])

    async def search(self, title: str) -> list[TmdbMovie]:
        self.searches.append(title)
        return [MOVIES[title]]

    async def lookup(self, tmdb_id: int) -> list[Provider]:
        if tmdb_id in self.failing:
            raise TmdbFetchError("boom")
        return self.providers.get(tmdb_id, [])


class Day:
    """Runs the source repeatedly, feeding stored records back as the previous state."""

    def __init__(
        self,
        fake: Fake,
        mine: frozenset[int] = frozenset({8}),
        free: bool = False,
        entries: list[WatchlistEntry] | None = None,
    ) -> None:
        self.fake = fake
        self.stored: dict[str, Record] = {}
        self.mine = mine
        self.free = free
        self.entries = [MATRIX, ALIEN] if entries is None else entries
        self.links: Links | None = None

    async def run(self, at: datetime) -> dict[str, Record]:
        source = StreamingSource(
            "k",
            self.mine,
            self.free,
            lambda: self.entries,
            lambda: {r.external_id: r.payload for r in self.stored.values()},
            1440,
            2880,
            search=self.fake.search,
            providers=self.fake.lookup,
            genres=self.fake.genre_names,
            filmstriben=self.links.filmstriben if self.links else None,
            disney=self.links.disney_links if self.links else None,
            titles=self.links.titles if self.links else None,
            now=lambda: at,
            sleep=_no_sleep,
        )
        for r in await source.fetch():
            self.stored[r.external_id] = r
        return self.stored


async def _no_sleep(_: float) -> None:
    return None


async def test_enters_set_sets_available_since_once_and_keeps_it() -> None:
    fake = Fake({603: []})
    day = Day(fake)
    stored = await day.run(D1)
    assert stored[MATRIX.uri].payload["available_since"] is None
    fake.providers[603] = [NETFLIX]
    stored = await day.run(D2)
    assert stored[MATRIX.uri].payload["available_since"] == "2026-12-05"
    stored = await day.run(D2 + timedelta(days=1))
    assert stored[MATRIX.uri].payload["available_since"] == "2026-12-05"


async def test_leaving_the_set_clears_and_return_resets() -> None:
    fake = Fake({603: [NETFLIX]})
    day = Day(fake)
    await day.run(D1)
    fake.providers[603] = [VIAPLAY]
    stored = await day.run(D2)
    assert stored[MATRIX.uri].payload["available_since"] is None
    assert stored[MATRIX.uri].payload["providers"] == [{"id": 76, "name": "Viaplay"}]
    fake.providers[603] = [NETFLIX]
    stored = await day.run(D2 + timedelta(days=1))
    assert stored[MATRIX.uri].payload["available_since"] == "2026-12-06"


async def test_free_toggle_counts_free_services_only_when_on() -> None:
    fake = Fake({603: [DRTV]})
    off = await Day(fake).run(D1)
    on = await Day(fake, free=True).run(D1)
    assert off[MATRIX.uri].payload["available_since"] is None
    assert on[MATRIX.uri].payload["available_since"] == "2026-12-04"


async def test_empty_service_list_surfaces_nothing() -> None:
    stored = await Day(Fake({603: [NETFLIX]}), mine=frozenset()).run(D1)
    assert all(r.payload["available_since"] is None for r in stored.values())


async def test_tmdb_id_cached_and_failed_film_keeps_previous_state() -> None:
    fake = Fake({603: [NETFLIX], 348: [NETFLIX]})
    day = Day(fake)
    await day.run(D1)
    assert fake.searches == ["The Matrix", "Alien"]
    fake.failing = {603}
    stored = await day.run(D2)
    assert fake.searches == ["The Matrix", "Alien"]  # ids come from the stored records
    assert stored[MATRIX.uri].payload["available_since"] == "2026-12-04"


async def test_unmatched_film_is_stored_without_providers() -> None:
    day = Day(Fake({}), entries=[WatchlistEntry("No Year", None, date(2026, 1, 1), "u")])
    stored = await day.run(D1)
    assert stored["u"].payload["tmdb_id"] is None
    assert stored["u"].payload["available_since"] is None


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def _names(settings: Settings) -> list[str]:
    return [s.name for s in default_registry(settings).all()]


def test_registered_only_with_a_tmdb_key() -> None:
    assert "streaming" not in _names(_settings())
    assert "streaming" not in _names(_settings(tmdb_api_key=""))
    assert "streaming" in _names(_settings(tmdb_api_key="k", streaming_my_services="8"))


def test_settings_parse_service_ids() -> None:
    s = _settings(streaming_my_services="8, x,337,", tmdb_api_key=" ")
    assert s.streaming_my_service_ids == frozenset({8, 337})
    assert s.tmdb_api_key is None
    assert s.streaming_free_services is False
    assert s.streaming_interval_minutes == 1440


async def test_my_services_names_stored() -> None:
    stored = await Day(Fake({603: [NETFLIX, VIAPLAY]})).run(D1)
    assert stored[MATRIX.uri].payload["my_services"] == ["Netflix"]


async def test_genres_are_stored_and_looked_up_once() -> None:
    fake = Fake({})
    day = Day(fake)
    await day.run(D1)
    stored = await day.run(D2)
    assert stored[MATRIX.uri].payload["genres"] == ["Action", "Science Fiction"]
    assert stored[ALIEN.uri].payload["genres"] == []
    assert sorted(fake.genre_calls) == [348, 603]


async def test_a_failed_genre_lookup_is_retried_next_time() -> None:
    fake = Fake({603: [NETFLIX]})
    fake.genres_down = True
    day = Day(fake)
    stored = await day.run(D1)
    assert "genres" not in stored[MATRIX.uri].payload
    assert stored[MATRIX.uri].payload["available_since"] == "2026-12-04"  # the rest is kept
    fake.genres_down = False
    stored = await day.run(D2)
    assert stored[MATRIX.uri].payload["genres"] == ["Action", "Science Fiction"]


FILMSTRIBEN = Provider(443, "Filmstriben")
DISNEY = Provider(337, "Disney Plus")


class Links:
    """Fake Filmstriben sitemap, Wikidata and TMDB titles."""

    def __init__(self) -> None:
        self.index: dict[str, str] | None = {"the-matrix": "https://filmstriben.dk/film/1/x"}
        self.disney: dict[int, str] | None = {348: "https://www.disneyplus.com/browse/entity-a"}
        self.index_calls = 0
        self.title_calls: list[int] = []

    async def filmstriben(self) -> dict[str, str]:
        self.index_calls += 1
        if self.index is None:
            raise TmdbFetchError("down")
        return self.index

    async def disney_links(self, ids: list[int]) -> dict[int, str]:
        if self.disney is None:
            raise TmdbFetchError("down")
        return {i: u for i, u in self.disney.items() if i in ids}

    async def titles(self, tmdb_id: int) -> Titles:
        self.title_calls.append(tmdb_id)
        danish = {348: "Alien - den 8. passager"}.get(tmdb_id)
        return Titles(danish, None)


async def _linked(
    links: Links, providers: dict[int, list[Provider]], day: Day | None = None
) -> Day:
    day = day or Day(Fake(providers), mine=frozenset({443, 337}))
    day.links = links
    await day.run(D1)
    return day


async def test_stores_the_film_page_on_filmstriben_and_disney() -> None:
    links = Links()
    day = await _linked(links, {603: [FILMSTRIBEN], 348: [DISNEY]})

    assert day.stored[MATRIX.uri].payload["links"] == {
        "Filmstriben": "https://filmstriben.dk/film/1/x"
    }
    assert day.stored[ALIEN.uri].payload["links"] == {
        "Disney Plus": "https://www.disneyplus.com/browse/entity-a"
    }
    assert links.title_calls == [603]  # for the Filmstriben title only, not for Disney+


async def test_tries_the_danish_title_and_reads_the_sitemap_once() -> None:
    links = Links()
    links.index = {"alien-den-8-passager": "https://filmstriben.dk/film/2/y"}
    day = await _linked(links, {603: [FILMSTRIBEN], 348: [FILMSTRIBEN]})

    assert day.stored[ALIEN.uri].payload["links"] == {
        "Filmstriben": "https://filmstriben.dk/film/2/y"
    }
    assert day.stored[MATRIX.uri].payload["links"] == {}
    assert links.index_calls == 1


async def test_keeps_the_links_when_a_lookup_fails() -> None:
    links = Links()
    day = await _linked(links, {603: [FILMSTRIBEN], 348: [DISNEY]})
    links.index = None
    links.disney = None
    await day.run(D2)

    assert day.stored[MATRIX.uri].payload["links"] != {}
    assert day.stored[ALIEN.uri].payload["links"] != {}


async def test_looks_nothing_up_for_other_services() -> None:
    links = Links()
    await _linked(links, {603: [NETFLIX]}, Day(Fake({603: [NETFLIX]})))

    assert links.index_calls == 0


async def test_stores_the_danish_title_for_drtv_and_asks_only_once() -> None:
    links = Links()
    day = Day(Fake({348: [DRTV]}), free=True)
    await _linked(links, {}, day)
    await day.run(D2)

    assert day.stored[ALIEN.uri].payload["danish_title"] == "Alien - den 8. passager"
    assert links.title_calls == [348]
