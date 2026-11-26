# What's on in Aalborg: source spike (#406, epic #53)

Checked 2026-11-25 from the dev host with plain HTTP requests (robots.txt, page source, the sites' own
JSON endpoints). Order of preference: official API, open data, iCal/RSS, JSON the site's own page
calls, HTML scraping last. Only what was actually fetched is stated as fact; everything else is marked
**unverified**. Terms of use were read only where noted. This is not legal advice.

## Findings

| Source | URL | Format found | Update frequency | robots.txt / terms | Recommendation |
|---|---|---|---|---|---|
| Skraaen (concert venue) | `https://skraaen.dk/wp-json/skraaen/v2/get-event-feed` | JSON array, the venue's own feed (title, start, event URL, ticket URL, min price). 137 events through 2028 at check time. Needs redirect-follow (`skraaen.dk`) | Live from the site's CMS (`cache-control: max-age=0`); 6 h polling is plenty | robots.txt allows everything except `/wp-admin/` (admin-ajax allowed). Site terms read 2026-11-26: silent on automated access (see #499) | **GO** (rung 4: a JSON call the site's own page makes). Kind `concert`. Undocumented, so it can change without notice |
| Nordisk Film Biografer Aalborg Kennedy (10 screens) and Aalborg City Syd | `https://www.nfbio.dk/biografer/aalborg-kennedy` (City Syd: `/biografer/aalborg-city-syd`, slug verified 2026-11-26) | Server-rendered HTML (Drupal): `<time datetime>` per day, screening link, room, time, version (2D/3D, language). No API, feed or JSON found | Live | robots.txt allows `/biografer/` and `/film/`, disallows `/showtime/`, `/order/`, `/search/`. Site terms read 2026-11-26: silent on automated access (see #499) | **Conditional**: HTML scraping, but one platform covers both cinemas (one adapter). Owner decision, see verdict |
| Biffen (independent cinema, Nordkraft) | `https://biffen.eu/` (`/kommende-film/`, `/filmdetaljer?movieId=N`) | HTML only, no feed or JSON found. Showtime markup **not examined** | Live | `Allow: /`. Terms **unverified** | **No-go** for now (a second, different HTML site) |
| Aalborg Teater | `https://aalborgteater.dk/forestillinger/` | Server-rendered tiles: title, link and the run's date range (`19. november – 19. december 2026`). Per-show times come from the Billetten ticket shop's own script (`get-event-details`), which answers 403 to anything but its own shop module, so it is **not** called | Live | robots.txt empty. Terms read 2026-11-26 (ticket-sales terms and cookie/privacy policy): silent on automated access | **Built**: one `theatre` event per production spanning its run, once a day. No per-show times, by design (no bot-protection evasion)
| Musikkens Hus / Aalborg Symfoniorkester | `https://musikkenshus.dk/` | Only LocalBusiness JSON-LD on the front page; no event feed found. robots.txt returned an empty body | n/a | Terms **unverified** | **No-go** (HTML scraping) |
| Kunsten (museum) | `https://www.kunsten.dk/` | Drupal front page, no feed found | n/a | Default Drupal robots.txt. Terms read 2026-11-26 (only a cookie/privacy policy): silent on automated access, see #503 | **Built** (#503): `/kalender-36` events and `/udstillinger-16` exhibitions, once a day |
| Det Jyske Opera | `https://jyske-opera.dk/` | Calendar page loads public JSON: `/endpoints-niks-pille/getdates?show=all` (concrete `datetime` per row) | Live | robots.txt has no disallow; no terms of use found, nothing forbidding automated access (checked 2026-11-26, issue #505) | **Built** (`jyske_opera.py`, kind `theatre`, once a day) |
| Nordkraft | `https://nordkraft.dk/kalender.aspx?start=dd-mm-yyyy&end=dd-mm-yyyy` | Server-rendered ASP.NET HTML, day.month without year | Live | `Allow: *`. No terms page; privacy policy is silent on scraping | **Built** (`nordkraft` adapter, daily, skips Skraaen and Biffen rows) |
| Aalborg Kongres & Kultur Center (AKKC) | `https://akkc.dk/` (the old `aalborgkongres.dk` does not resolve) | The programme page calls public JSON `/wp-admin/admin-ajax.php?action=bbh_filter_events` (one row per date, with timestamp, hall, lowest price, genres) | Live | `Allow: /`. Policies page (whistleblower, personal data, cookies, photo) is silent on automated access (checked 2026-11-26, #507) | **Built** (`akkc.py`, once a day) |
| Gigantium | `https://gigantium.dk/` (`www.` does not resolve) | The Events Calendar REST feed `/wp-json/tribe/events/v1/events` | Live | `Allow` with only calendar-view params disallowed. Sales terms and privacy policy are silent on automated access (checked 2026-11-26, #507) | **Built** (`gigantium.py`, once a day). Only hall categories (ice hockey matches etc.); swimming and sauna sessions are skipped. No concerts listed there at the moment |
| Studenterhuset in Aalborg | not found | `studenterhuset.com` is the Copenhagen venue (WordPress, RSS is blog posts only), not Aalborg | n/a | n/a | **Unverified**, drop from list |
| KultuNaut (national culture calendar; powers many municipal/tourism calendars) | `https://www.kultunaut.dk/` | Offers data integrations (widget, "special calendars") on request. No public feed URL found | Live (events approved in 1-2 days) | robots.txt disallows only internal paths. **Terms of use: free for private use; "commercial reuse, systematic copying, scraping, resale or embedding ... requires a prior written agreement"** | **Needs owner decision**: email kultunaut@kultunaut.dk and ask for a data/feed agreement for personal use. Best single route to theatres, venues, exhibitions and markets. Do not scrape |
| Visit Aalborg (now Enjoy Nordjylland) | `https://www.visitaalborg.dk/` redirects to `https://www.enjoynordjylland.dk/aalborg`; events at `/nordjylland/oplevelser/begivenheder-i-nordjylland` | Next.js page with the first ~8 calendar cards server-rendered (title, place, date range, link). The rest load through `/api/*` | Live | `robots.txt` disallows `/api/*` and `/search*`; the HTML calendar page is not disallowed. No terms page found (only a cookie policy) | **Built**: HTML cards only, never `/api/*`; Aalborg or place-less cards kept, other towns dropped; kind `other`, venue "Visit Aalborg", once a day. Only the first few events are reachable this way
| Aalborg Kommune | `https://www.aalborg.dk/` | No event feed found; robots.txt allows all. Search for an Aalborg events dataset on open data portals found none (web search only; the opendata.dk API was not queried successfully) | n/a | `User-Agent: *` with no disallow | **No-go** (nothing machine-readable found; open-data check **incomplete**) |
| Official APIs / open data in general | n/a | None found for any Aalborg cinema, venue or Visit Aalborg | n/a | n/a | Nothing at rungs 1-3 |

Not checked: Aalborg Zoo, sport clubs (AaB, Aalborg Håndbold), Aalborg Kongres programme, Hjallerup Marked and
other markets, Eventbrite/Billetlugen/Ticketmaster APIs (these would need keys or agreements and were out of
the order of preference for a first pass).

## Verdict

**Overall: NARROW GO, otherwise STOP.**

- Exactly one source has clean data without scraping: Skraaen (concerts, with prices and ticket links).
- Cinemas, theatres and the other venues all need HTML scraping, and they are different sites
  (Nordisk Film, Biffen, Aalborg Teater, Musikkens Hus, Kunsten, Nordkraft, Jyske Opera). Per the epic's own
  rule this is the "several different sites need HTML scraping" case: **stop the broad plan**, the upkeep is
  high for a small return.
- Allowed exception: Nordisk Film is two of Aalborg's three cinemas on one platform, structured and with a
  robots.txt that permits the program pages. If the owner wants film showtimes (the epic's first priority),
  one scraper for it is defensible. Its terms were not read; check `https://www.nfbio.dk/` conditions first.
- The better route to theatres/venues/culture is a data agreement with KultuNaut, which would replace most
  scrapers with one feed. That needs the owner to ask; until then do not touch KultuNaut automatically.

## Effect on follow-up issues

- #407: build the event record, adapter interface, dedupe and the **Skraaen** adapter only; Nordisk Film
  adapter only if the owner agrees to one HTML scraper.
- #408: blocked on a KultuNaut agreement; otherwise close.
- #409, #410: still valid, but scoped to what #407 delivers (concerts, optionally films).

## Fixtures

`tests/fixtures/whats_on/` holds small hand-written, scrubbed examples with the same shape as the real
responses (invented titles, `.example` hosts): `skraaen_event_feed.json` and `nordisk_film_program.html`.
`tests/unit/test_whats_on_fixtures.py` checks that they parse; no live calls.
