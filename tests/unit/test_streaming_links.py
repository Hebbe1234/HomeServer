import httpx
import respx

from homeserver.sources.streaming.links import (
    FILMSTRIBEN_SITEMAP,
    WIKIDATA_SPARQL,
    WatchLink,
    fetch_disney_links,
    fetch_filmstriben_index,
    slug,
    watch_links,
)

SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://filmstriben.dk/film/1/parasite</loc></url>
<url><loc>https://filmstriben.dk/film/2/portraet-af-en-kvinde-i-flammer</loc></url>
<url><loc>https://filmstriben.dk/film/3/europa</loc></url>
<url><loc>https://filmstriben.dk/film/4/europa</loc></url>
<url><loc>https://filmstriben.dk/categories</loc></url>
</urlset>"""


def test_slug_spells_danish_letters_and_drops_punctuation() -> None:
    assert slug("Portræt af en kvinde i flammer") == "portraet-af-en-kvinde-i-flammer"
    assert slug("Åh, Søren: Amélie!") == "aah-soeren-amelie"


@respx.mock
async def test_filmstriben_index_skips_titles_that_two_films_share() -> None:
    respx.get(FILMSTRIBEN_SITEMAP).respond(text=SITEMAP)
    async with httpx.AsyncClient() as client:
        index = await fetch_filmstriben_index(client)

    assert index == {
        "parasite": "https://filmstriben.dk/film/1/parasite",
        "portraet-af-en-kvinde-i-flammer": (
            "https://filmstriben.dk/film/2/portraet-af-en-kvinde-i-flammer"
        ),
    }


@respx.mock
async def test_disney_links_prefer_the_browse_id_over_the_movie_id() -> None:
    def row(tmdb: str, **values: str) -> dict[str, object]:
        return {k: {"value": v} for k, v in {"tmdb": tmdb, **values}.items()}

    route = respx.get(WIKIDATA_SPARQL).respond(
        json={
            "results": {
                "bindings": [
                    row("597", browse="entity-abc", movie="1vX"),
                    row("207", movie="67w"),
                    row("11"),
                ]
            }
        }
    )
    async with httpx.AsyncClient() as client:
        links = await fetch_disney_links(client, [597, 207, 11])

    assert links == {
        597: "https://www.disneyplus.com/browse/entity-abc",
        207: "https://www.disneyplus.com/movies/wd/67w",
    }
    assert '"597" "207" "11"' in route.calls[0].request.url.params["query"]


def test_watch_links_use_the_film_page_when_known_and_a_search_otherwise() -> None:
    links = watch_links(
        "Amélie & co",
        ["Disney Plus", "Filmstriben", "DRTV", "HBO Max"],
        {"Disney Plus": "https://www.disneyplus.com/browse/entity-abc"},
    )

    assert links == [
        WatchLink("Disney Plus", "https://www.disneyplus.com/browse/entity-abc", True),
        WatchLink(
            "Filmstriben",
            "https://www.filmstriben.dk/search?text=Am%C3%A9lie%20%26%20co",
            False,
        ),
        WatchLink("DRTV", "https://www.dr.dk/drtv/soeg?q=Am%C3%A9lie%20%26%20co", False),
        WatchLink(
            "HBO Max", "https://www.hbomax.com/search/result?q=Am%C3%A9lie%20%26%20co", False
        ),
    ]


def test_watch_links_leave_out_a_service_with_no_page_and_no_search() -> None:
    assert watch_links("X", ["Disney Plus", "Allente"], None) == []


def test_drtv_and_filmstriben_are_searched_by_the_danish_title() -> None:
    links = watch_links("Spirited Away", ["DRTV", "Filmstriben", "HBO Max"], None, "Chihiro")

    assert [link.url for link in links] == [
        "https://www.dr.dk/drtv/soeg?q=Chihiro",
        "https://www.filmstriben.dk/search?text=Chihiro",
        "https://www.hbomax.com/search/result?q=Spirited%20Away",
    ]
