# Streaming radar (#848)

Tells me when a Letterboxd watchlist film lands on a Danish subscription service.

## TMDB terms check (2026-12-04, #962)

Source: https://www.themoviedb.org/api-terms-of-use (last updated 2023-10-20).

- Licence is non-exclusive, non-transferable and for non-commercial use; commercial use needs a
  separate agreement. A private, free home-server hub is non-commercial, so this use is allowed.
- Attribution: show the TMDB logo (less prominent than our own) and the notice "This product uses
  TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB." Any UI that
  shows TMDB-derived data must carry it. Provider data originates from JustWatch, which TMDB asks
  to be credited as well.
- Do not cache TMDB data longer than 6 months; no ML/AI training on it; no excessive bandwidth
  (no numeric limit published, so keep to one polite batch per day).
- A free API key is needed (human issue #961); code and tests run on fixtures only.

## Code

- `sources/streaming/client.py`: `search_movies`, `fetch_dk_providers` (DK flatrate and free, no ad-supported).
- `sources/streaming/matcher.py`: exact normalised title + year to one distinct tmdb id;
  entries with no year, no hit, or several different ids are returned as unmatched.

## Surfaces (#964)

- `GET /streaming/now`: watchlist films that arrived on one of my services in the last 30 days,
  newest first, plus the required JustWatch/TMDB attribution text, `as_of` and `stale`.
- MCP `get_film_night` carries the same list as `now_streaming` (omitted when empty).
- Web: a "Now streaming" list on the Media page and a "New on your services" line in the
  Thursday-Saturday film-night card. Both hide when there is nothing new or the data is stale, and
  always show the attribution next to data.

## Watch links

Each film carries `watch`: one link per service it is on, shown in the film pop-up on the Media page.

| Service | Link | Source | Why |
|---|---|---|---|
| Jellyfin | film page, first in the row | the hub's Jellyfin records, `https://jellyfin.<public host>` | only when the film is in the Jellyfin library |
| Disney+ | film page | Wikidata (P4947 to P13902 / P7595), CC0 | Disney+ itself is never fetched |
| Filmstriben | film page, else search | public sitemap, matched on the TMDB, Danish or original title | no terms found against it |
| DR TV | search | none | terms forbid systematically collecting links to DR content (https://www.dr.dk/om-dr/vilkaar-paa-drdk) |
| HBO Max | search | none | terms forbid robots and data collection (https://www.hbomax.com/terms-of-use/da-emea) |
| Netflix, Prime Video | search | none | |

DR TV and Filmstriben are searched by the Danish title from TMDB, when it has one.
A title that two Filmstriben films share gets the search link. A failed lookup keeps the previous link.
The lookups run inside the daily radar run (terms checked 2026-12-28).
