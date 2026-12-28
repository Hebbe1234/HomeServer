"""Where "watch on <service>" points: the film's own page when known, else the service's search.

Filmstriben's pages come from its public sitemap and Disney+ pages from Wikidata. DR's terms forbid
systematically collecting links to their content and HBO Max's forbid automated collection, so those
two only ever get a search link built from the title.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from homeserver.sources.streaming.client import TmdbFetchError

FILMSTRIBEN = "Filmstriben"
DISNEY = "Disney Plus"
FILMSTRIBEN_SITEMAP = "https://filmstriben.dk/sitemap.xml"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
USER_AGENT = "homeserver-streaming-radar/1.0"

# Keyed by the TMDB provider name. A service without a working search URL is not listed.
SEARCH_URLS = {
    "Amazon Prime Video": "https://www.primevideo.com/search?phrase={}",
    "DRTV": "https://www.dr.dk/drtv/soeg?q={}",
    FILMSTRIBEN: "https://www.filmstriben.dk/search?text={}",
    "HBO Max": "https://www.hbomax.com/search/result?q={}",
    "Netflix": "https://www.netflix.com/search?q={}",
}

# These two are Danish catalogues, so they are searched by the Danish title.
DANISH_CATALOGUES = ("DRTV", FILMSTRIBEN)

_FILM_PAGE = re.compile(r"<loc>(https://filmstriben\.dk/film/\d+/([^<]+))</loc>")


class LinkFetchError(TmdbFetchError):
    """A link catalogue could not be read."""


@dataclass(frozen=True)
class WatchLink:
    service: str
    url: str
    direct: bool  # the film's own page, not a search


def watch_links(
    title: str,
    services: list[str],
    stored: Mapping[str, str] | None,
    danish_title: str | None = None,
) -> list[WatchLink]:
    links = []
    for service in services:
        url = (stored or {}).get(service)
        if url:
            links.append(WatchLink(service, url, True))
        elif service in SEARCH_URLS:
            wanted = (danish_title if service in DANISH_CATALOGUES else None) or title
            search = SEARCH_URLS[service].format(quote(wanted, safe=""))
            links.append(WatchLink(service, search, False))
    return links


def slug(title: str) -> str:
    """The title as Filmstriben writes it in an address."""
    spelled = title.casefold().replace("æ", "ae").replace("ø", "oe").replace("å", "aa")
    plain = unicodedata.normalize("NFKD", spelled).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


async def _get(client: httpx.AsyncClient, url: str, **params: str) -> httpx.Response:
    try:
        response = await client.get(url, params=params or None, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise LinkFetchError(f"link lookup failed: {type(exc).__name__}") from None
    return response


async def fetch_filmstriben_index(client: httpx.AsyncClient) -> dict[str, str]:
    """Film pages by title slug. A slug that two films share is left out rather than guessed."""
    text = (await _get(client, FILMSTRIBEN_SITEMAP)).text
    pages: dict[str, str | None] = {}
    for url, name in _FILM_PAGE.findall(text):
        pages[name] = None if name in pages else url
    return {name: url for name, url in pages.items() if url}


async def fetch_disney_links(client: httpx.AsyncClient, tmdb_ids: list[int]) -> dict[int, str]:
    """Disney+ film pages by TMDB id, from the ids Wikidata records (P4947 to P13902 or P7595)."""
    values = " ".join(f'"{i}"' for i in tmdb_ids)
    query = (
        "SELECT ?tmdb ?browse ?movie WHERE { "
        f"VALUES ?tmdb {{ {values} }} ?film wdt:P4947 ?tmdb . "
        "OPTIONAL { ?film wdt:P13902 ?browse } OPTIONAL { ?film wdt:P7595 ?movie } }"
    )
    response = await _get(client, WIKIDATA_SPARQL, query=query, format="json")
    try:
        rows: list[dict[str, Any]] = response.json()["results"]["bindings"]
        links: dict[int, str] = {}
        for row in rows:
            tmdb_id = int(row["tmdb"]["value"])
            if "browse" in row:
                links[tmdb_id] = f"https://www.disneyplus.com/browse/{row['browse']['value']}"
            elif "movie" in row:
                url = f"https://www.disneyplus.com/movies/wd/{row['movie']['value']}"
                links.setdefault(tmdb_id, url)
    except (ValueError, KeyError, TypeError) as exc:
        raise LinkFetchError(f"link lookup failed: {type(exc).__name__}") from None
    return links
