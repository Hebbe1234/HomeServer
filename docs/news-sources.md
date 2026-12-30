# News sources spike (issue #402, for #344 breaking news)

Checked on 2026-11-25 by fetching the real URLs with a descriptive User-Agent
(`HomeServerBot/1.0 (personal hub)`), one request per URL. Nothing here was guessed.

| Source | Feed URL (confirmed) | Breaking marker | Update frequency | Conditional requests | Terms / robots | Recommendation |
|---|---|---|---|---|---|---|
| DR | `https://www.dr.dk/nyheder/service/feeds/senestenyt` ("Kort nyt"), plus per-section feeds listed on https://www.dr.dk/nyheder/dr-nyheder-som-rss-feed (indland, udland, penge, politik, sporten, vejret, regionale/nord, ...) | **None in the RSS.** Items have only `title`, `link`, `guid`, `pubDate` and sometimes `media:content`; no `category`, no prefix such as "BREAKING". DR's own article data has a `publications[].breaking` flag, but it is not exposed in any RSS feed. | Several items per hour; `Cache-Control: max-age` about 90-110 s | `ETag` (weak) present; no `Last-Modified` seen | DR's RSS page says the feeds "frit kan benyttes". `robots.txt` blocks AI crawlers (GPTBot, ClaudeBot and similar) but not generic agents; a polite 3-minute poll of RSS is fine for personal use | **Skip** for now: no reliable marker in the feed. Revisit only if DR documents a breaking flag or feed. |
| TV 2 | **None found.** `/rss`, `/rss/seneste`, `/rss.xml`, `/feed`, `/feeds/rss`, `tv2.dk/rss` all return 404 and the front page has no `rel="alternate"` feed link. | n/a | n/a | n/a | `robots.txt` allows `*` and blocks named AI crawlers (it points to https://tv2.dk/ai.txt); no feed terms found | **Skip**: no feed URL could be confirmed. Needs the owner to supply a feed URL if one is known. |
| Nordjyske | `https://www.nordjyske.dk/rss/nyheder` (301 to `nordjyske.dk`, then 200 `text/xml`); `/rss` is an HTML page | **None.** Items carry a section `category` (e.g. "Erhverv") but no breaking flag or title prefix. | Several items per hour | No `ETag` or `Last-Modified` seen | `robots.txt` allows `*` (except `/assets/`) and blocks named AI crawlers; articles may be paywalled (linking a headline is fine; no paywall workarounds) | **Skip**: no reliable breaking marker; a heuristic would fire on ordinary news. |

## Result

None of the three sources offers a verified breaking marker in a feed we can poll, so, as the issue
asks, the recommendation is to skip all three rather than invent a heuristic. #403-#405 are blocked
on a decision from the owner: for example supply a TV 2 breaking feed URL, accept a weaker rule
(DR "Kort nyt" items as "latest news", which is not breaking news), or drop the feature.
No fixtures were added because no source was chosen.

## Edition terms re-check (issue #995, 2026-12-04)

Re-read before enabling the morning fetch for The Edition (#856). One request per page with the
`HomeServerBot/1.0 (personal hub)` User-Agent, no more.

- **DR**: https://www.dr.dk/nyheder/dr-nyheder-som-rss-feed (308 to the same page, then 200) still
  says the RSS feeds "frit kan benyttes" (can be used freely). The general terms page is
  https://www.dr.dk/om-dr/vilkaar-paa-drdk; the RSS page itself sets no further conditions. We use
  the "Kort nyt" feed (`senestenyt`), keep only title, link, outlet and time, and link back to dr.dk.
  Finding: allowed for a personal, non-commercial hub.
- **Nordjyske**: `https://www.nordjyske.dk/rss/nyheder` (301, then 200 `text/xml`) is a public RSS 2.0
  feed that publishes headline, link, section and `pubDate`; the channel only states
  `copyright: Det Nordjyske Mediehus` and gives a web master contact, with no usage terms in the
  feed. No `ETag` or `Last-Modified` was sent, so every fetch is a full download (once a day). Articles
  may be behind a paywall: we store only the public headline and link, and never fetch article pages
  or work around the paywall. Finding: acceptable under the scraping policy (no terms forbid it);
  Nordjyske keeps its copyright, so only the headline and link are kept, nothing else.
- The feed titles and links carry Nordjyske's `utm_*` tracking parameters; they are stripped from the
  stored link.

The fetch is off by default (`HOMESERVER_EDITION_ENABLED=false`). Settings: `edition_dr_url`,
`edition_nordjyske_url`, `edition_interval_minutes` (at least 1440). The source also refuses to ask the
same feed twice within 20 hours, sends `If-None-Match` when the feed gave an `ETag` (a 304 is handled),
and a failing outlet is shown in the source's `last_error` without blocking the other.

## The Edition on screen (issue #998)

The first page has a "News" button with the number of stories in its Sources row (when an edition
exists for today), linking to `#/edition`. The page
lists the stories with a "Save to read later" link per item (Instapaper's add page) and ends with the
closing line "That is the paper. You are done until tomorrow." It is fetched once per visit and never
refreshed during the day; Saturday shows Slow Saturday. When the edition is disabled (`GET /edition`
answers 404) or not built yet, there is no button and the page says so quietly. Hub data panels:
"Edition: headlines per day"; the last fetch is in "Source freshness".

## The news source (issue #403, breaking headlines)

`NewsSource` (`src/homeserver/sources/news/`) polls the feeds in `HOMESERVER_NEWS_FEEDS` every 3 minutes
(stale after 20) with `If-None-Match` / `If-Modified-Since` and the `HomeServerBot/1.0` User-Agent; a 304 is
a quiet no-op. Each entry is `{"name", "url", "marker"}` where `marker` is `category:<text>` (the item has
that `<category>`) or `title_prefix:<text>` (the title starts with it, stripped from the stored title).
It stores one `breaking` record per flagged item, keyed by link (title, link, source, published), only
when published within the last 3 hours; undated items are skipped. If every feed fails the run fails and
the source goes stale.

**Nothing fires by default.** The spike above found no verified breaking marker for DR, TV 2 or
Nordjyske, and the source never guesses: `HOMESERVER_NEWS_FEEDS` is empty, so the source is not even
registered. Add a feed there only once a marker is confirmed for it. Hub data panel: "News: last run and
staleness" (health only).

### Breaking items API (issue #404)

`GET /news/breaking` returns `{"items": [...]}`: `news` records published within the last 3 hours and not
dismissed, newest first, each with `id` (first 16 hex of the SHA-256 of the link), `title`, `link`,
`source`, `published` and `minutes_ago`. `POST /news/breaking/{id}/dismiss` hides an item for every client
for 24 hours (table `news_dismissal`, rows older than 24 h are pruned on the next dismissal); dismissing
twice is fine and an unknown id (no such item in the last 24 h) is 404. The MCP tool `get_breaking_news`
(public data) returns the same list. With no feed configured the list is always empty.
