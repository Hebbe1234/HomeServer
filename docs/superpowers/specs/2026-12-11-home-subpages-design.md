# Lean home page with topic subpages (design)

Date: 2026-12-11. Status: implemented (epic #1361, 2026-12-11).

## Intent and why

The Day screen loads slowly. It mounts about 34 data hooks at once (one request each) and renders around 40 optional cards. The owner wants a clean first page and the rest on subpages.

## Measured (2026-12-11, against the live hub, 10.0.0.183:8000)

- `GET /rhythms/overdue` takes about 8 s on every call (3 of 3 repeats). It is the single slowest request and is fired on every home-page load.
- Next slowest: `/tasks/graveyard` ~1.0 s, `/meter` ~0.8 s, `/horizon` ~0.5 s, `/server/health` ~0.5 s, `/brief` ~0.4 s.
- `/commute` returns 34 KB; most others are under 2 KB.
- `/today` (the timeline) takes ~40 ms. The first screen's own data is fast; the cost is everything around it.

Not yet measured: browser-side bundle cost and total time to first paint (do this in the plan's first task, as the "before" number).

## Goals

- First page shows only: clock, weather (sidebar), search, daily brief, the todo/calendar timeline with day navigation, plus a Sources/topic links row and one "needs attention" line.
- First load drops from about 34 requests to about 5-6.
- Everything else lives on topic subpages whose data is fetched only when the page is opened.
- The slow `/rhythms/overdue` endpoint is fixed or cached, so the subpage that uses it is not slow either.

## Non-goals

- No change to what the cards say or how they look; they move, they are not redesigned.
- No new data sources.
- Guest mode keeps working: private cards stay hidden on subpages as on the Day screen today.

## Anti-goals

- Urgent things (birthday today, almanac due soon, re-entry, arr disk full) must not disappear. They surface on the first page through the attention line.
- Nothing may be reachable only by guessing a URL; every subpage is linked from the first page.

## Approaches considered

1. Hub page plus a few topic subpages, data fetched per page. **Chosen by owner.**
2. Keep all cards, defer them until after first paint. Rejected: still ~34 requests per visit and a cluttered page.
3. One subpage per card (~40). Rejected: too much navigation for small cards.

## Design

**First page (`#/`)** keeps `Clock`, `WeatherNote`, `SearchBox`, `BriefCard`, `DayNav`, `Timeline`, `HubBanner`, the health note, and a topic-links row (replacing today's `SourcesRow` placement). Hooks for the removed cards are removed from `DayScreen`.

**Topic subpages** (routes `#/t/<topic>`, using the existing hash router in `web/src/route.ts`; code-split with `React.lazy` so the main bundle shrinks). Proposed grouping, a call to be refined in the plan:

- Today & home: price, fuel, commute, pocket, pet, film night, arr shelf, shipped
- Outdoors: fresh air, light, sun patch, sky, nature, novelty, unusual weather, fjord, meter
- Me: Garmin, check-in, wishes, welfare, birthdays, quest, rhythms, circle, library, week margin, horizon
- Housekeeping: almanac, facts, graveyard, triage, edition, night shift, re-entry card
- Stay on the first page (cheap, and the Sources row is the only way into the source pages): source notes and the Sources row

Each subpage calls only the hooks for its cards. The existing `NoteBudget` limit stays per page.

**Attention line.** A new small endpoint (working name `GET /attention`) returns the already-defined urgent items server-side (birthday within 1 day, almanac within `ALMANAC_URGENT_DAYS`, re-entry, arr disk warning, welfare nudge), each with the topic page to open. The first page renders one line from it, linking to that page. One request replaces the per-card hooks that decided "urgent" in the browser. If the endpoint fails, the line is simply absent (the first page must never block on it).

**Slow endpoint.** Investigate why `detect_overdue` in `src/homeserver/rhythms.py` takes ~8 s (suspect: per-task history queries or Todoist work done per request). Fix the query, or cache the result for a few minutes. Done as its own PR, ahead of the page split, since it helps today's page immediately.

## Constraints

- Project rules apply: TDD, one PR per task, no GitHub Actions (run the relevant checks locally and deploy manually), trunk-based on `master`.
- Per owner rules, new sources and agents get Grafana/wiki entries; this change adds none, but the new `/attention` endpoint should be mentioned in the wiki page for the home screen if one exists.
- Existing tests (`App.test.tsx`, `App.nav.test.tsx`, `App.status.test.tsx` and the card tests) move with the cards.

## Left to the builder

- Final topic grouping and names.
- Whether the attention line shows one item or a count plus the most urgent.
- Whether `/attention` reuses the existing per-card endpoints internally or reads the underlying tables.
- Prefetch of subpage data on hover/tap (nice-to-have, only if opening a subpage feels slow).

## Order of work (for the plan)

1. Measure the "before" load in the headless browser.
2. Fix `/rhythms/overdue`.
3. Add `/attention` and its first-page line.
4. Add the topic-page shell and routes, then move cards one topic at a time.
5. Remove the moved hooks from `DayScreen`; measure the "after" load.
