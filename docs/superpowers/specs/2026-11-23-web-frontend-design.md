# Web frontend (replaces Home Assistant on the tablets): design

Status: draft, awaiting approval. Date: 2026-11-23.

## Intent and why

The tablets around the home should show the hub's data on a page we own, instead of Home
Assistant (HA). The owner does not like how HA looks and wants to be creative by starting from
scratch. The page is also the place where the owner will want to grow more ("a more complex setup as
we go on"), so the front end is a proper React application, not a throwaway page.

The first screen is the "Day" screen: **what is next for me today?** One timeline merges calendar
events and tasks in time order with a "now" marker. The weather is a small side note, not a
widget. A mood reference (paper-light, editorial, serif date, accent colour for "now") was
agreed from a mockup of three directions; the exact styling is the builder's call within that mood.

## Goals

- A React + TypeScript single-page app, served by the existing HomeServer app (same origin, no new
  service), full-screen on LAN tablets and usable in a normal browser.
- **Day screen**: left column with the date and a compact weather note (temperature, condition,
  wind); right column with the timeline of today's events and tasks, a "now" marker, and tomorrow's
  first items after today's. Auto-refresh about once a minute; the clock and "now" marker move
  without a data fetch.
- **Touch**: swipe or tap to change day (read-only look at other days); tap an item to see its
  details; **tap a task to complete it** (writes to Todoist, see "Writes").
- **Honest about stale or missing data**: every block shows its own small note when its source is
  stale ("Weather: 2 h old") or missing, never a made-up value (the #107 requirement: no 0 °C).
- A new hub endpoint returning the merged, time-ordered day, usable by the page and by Claude (MCP
  tool), so merge logic lives once, in Python, with tests.
- Built and tested in CI; shipped inside the existing Docker image (multi-stage build, so the server
  needs no Node).
- Phone width must not break (the page is also opened on a phone), but tablets are the target.

## Non-goals

- Smart-home or device control (HA remains the future smart-home layer, per the main design; it is
  not part of the default stack after this work, see "Home Assistant").
- Adding, editing, snoozing tasks; creating or editing calendar events (later, after v1).
- Other screens (library, lifelog, daily brief, rooms with different content): the app is built so
  they can be added, but only the Day screen is delivered here.
- User accounts, login, per-tablet identity.
- Offline mode / service worker.

## Anti-goals (a failure even if it technically works)

- Showing a stale number as if it were current.
- A page that looks like a generic dashboard of widgets; the timeline-of-my-day idea is the point.
- Anyone on the LAN being able to do more than the page does (see "Writes").
- Needing Node, a dev server or manual steps on the home server to deploy.

## Constraints

- Existing stack: FastAPI app in one container, Postgres, strict mypy, ruff, pytest; deploy via the
  self-hosted runner and `deploy/deploy.sh` (health-checked, rolls back). Docker/compose steps are
  verified in CI only; the dev host has no root, no Docker and no Node (Node must be installed in
  user space, e.g. via a version manager, or tests run in CI).
- The API has no authentication on the LAN and a `Host` allow-list (`HOMESERVER_ALLOWED_HOSTS`,
  issue #39). Tablets reach the app by the server's LAN IP, so that IP must be in the allow-list.
- Stale data uses the existing `as_of` / `stale` pattern; the UI must use it, not recompute it.
- Todoist is the only task store; the token is a server-side secret and never reaches the browser.
- Google Calendar access is read-only (consent scope); calendar stays read-only.
- Private repo on the free plan: merge gating is by discipline; one branch + PR per task, TDD, CI
  green before merge.

## Approaches considered

How to build the page:

1. **Plain HTML/CSS/JS served by FastAPI + a small "today" endpoint.** No build step, easiest to
   restyle, least machinery. Rejected by the owner as not future-proof for the complex setup they
   expect.
2. **Server-rendered pages (Jinja + htmx).** Logic stays in Python. Less suited to fluid touch
   gestures and animation; rejected.
3. **React app with a build step (chosen by the owner).** Most flexible for a richer, creative UI
   and for more screens later. Costs a Node toolchain in CI and the Docker build; accepted.

The owner chose approach 3, explicitly for future growth.

Where the merged "today" logic lives: in the hub (new endpoint) rather than in the browser, so the
page stays simple, the logic is typed and tested in Python, and Claude gets the same view over MCP.
(This is a proposal of mine, not something the owner decided.)

## Design

### Hub changes (Python)

- `GET /today?date=YYYY-MM-DD` (default: today in the server's time zone): returns
  `{date, items[], weather, sources}`. `items` are events and tasks, each with `kind`
  (`event` | `task`), `id`, `title`, `start`/`end` or `due`, `all_day`, and ordering fields so the UI
  needs no sorting. Tasks without a time sort into an "anytime" group; overdue tasks sort first and
  are flagged. `weather` is the current block from the weather source. `sources` carries per-source
  `as_of` and `stale` so each block can show its own note. A source with no data yet is reported as
  missing, not as an error for the whole response.
- `POST /tasks/{id}/complete`: closes the task in Todoist and then refreshes the stored task
  snapshot (or removes it) so the next `/today` reflects it. Returns 404 for an unknown task and 502
  when Todoist rejects or is unreachable. Idempotent.
- A matching MCP tool `get_today` (read-only; completing tasks stays out of MCP in v1).
- Static file serving of the built app at `/` (with SPA fallback to `index.html`), without
  shadowing `/health`, `/weather`, `/tasks`, `/events`, `/sources`, `/oauth`, `/mcp`, `/today`. Cache
  headers: hashed assets long-lived, `index.html` no-cache, so a tablet picks up a new deploy on
  its next refresh.

### Front end (React)

- Vite + React + TypeScript (strict), plain CSS/CSS modules or a small styling approach of the
  builder's choice; no heavy component library, since the look is custom. A data-fetching library
  (for polling, caching and optimistic updates) is fine.
- Day screen as above. Day navigation by horizontal swipe plus visible previous/next controls.
- Task completion is optimistic: the item animates out immediately, with rollback and a visible
  error note if the request fails.
- Large touch targets, no hover-only affordances, `prefers-color-scheme` ignored for v1 (the paper
  mood is the design); a night/dim mode is a follow-up.
- The app tells its own freshness: if the hub itself is unreachable it shows a clear "can't reach
  the hub" state with the time of the last good data, and keeps retrying.
- Tests: unit/component tests (Vitest + Testing Library) for the timeline ordering display, stale
  notes, and the completion flow; one end-to-end smoke test with Playwright against the built app
  with a stubbed API.

### Build and deploy

- `Dockerfile` becomes multi-stage: a Node stage builds the app, the final Python image copies the
  built files in. No Node on the server.
- CI gains a front-end job (install, typecheck, lint, test, build); the compose smoke job also
  checks that `/` serves the app and `/today` answers.
- The server's tablets open `http://<server-lan-ip>:8000/` (the app's existing port). No new port.

### Writes (security)

Completing a task is the first write the hub ever does (the main design said read-only in v1; this
is a deliberate, narrow exception chosen by the owner). Anyone who can reach the app on the LAN can
complete tasks. For v1 this is accepted given the LAN-only, single-user setting, with these limits:
the write endpoint is only `POST /tasks/{id}/complete`, takes no free-form input, and only acts on
a task id the hub already holds; the Todoist token stays on the server; the `Host` allow-list must be
configured (#39). A shared secret or per-tablet token is a follow-up if the LAN is ever shared.

### Home Assistant

Update 2026-11-23 (owner decision): Home Assistant is dropped now, not later. Nothing used it yet,
and nothing replaces it in the stack: the hub app serves the web app itself. Removal is the first
issue of the epic (#162: service, config, tests, CI jobs, backup step, docs; deploy runs with
`--remove-orphans`), done before the front-end skeleton because both touch `Dockerfile`,
`compose.yaml` and CI. Deleting the old `ha_config` volume on the server is a separate owner-only
issue. The Home Assistant issues (#6 and children, #65, #67, #68, #107) and the HA i18n issues
(#128-#133) were closed as superseded. The "smart home later" idea in the main design is
unaffected: if HA ever returns, it returns for devices, not as the dashboard.

## Parts the owner decided

- A web page of our own instead of HA; React; the Day-timeline direction (mood "C").
- Touch interaction in v1: change day, details, tap-to-complete tasks; adding/snoozing later.
- Calendar stays read-only.

## Parts I decided (the owner can overrule)

- The `/today` endpoint design and putting the merge logic in the hub.
- Same app, same port, same origin; no separate web server or container.
- Light mood only in v1 (no dark mode), tablets first, phone must not break.
- Write endpoint is unauthenticated on the LAN in v1.
- (Superseded, see "Home Assistant": HA is removed first, not kept.)

## Left to the builder

- Exact visual design within the agreed mood: typography, colours, spacing, animation.
- Choice of styling approach and data-fetching library; Node version and package manager.
- Wire format details of `/today` beyond the fields above; how "anytime" and overdue tasks look.
- Breakdown into issues and PRs (the expected shape: hub endpoints, front-end skeleton with CI and
  Docker, Day screen, day navigation, task completion; HA removal comes first).

## Details settled after the builder check (my calls, checked against the code)

- **Data window and time zone.** `/today` reads only the stored snapshots (no live calls to Todoist or
  Google, so polling every minute is cheap). Calendar snapshots cover now to +14 days
  (`DAYS_AHEAD`); the Todoist snapshot holds every active task. Past days are not available: day
  navigation covers today to +13 days, and a date outside the window returns an empty day with a
  "no data" note. "Day" boundaries use the server time zone (`TZ`, default Europe/Copenhagen), not
  the tablet's. A task with a date only belongs to that day's "anytime" group; a task with a time is
  placed at that time; overdue tasks show on today, first, flagged.
- **Ordering (done in the hub, tested there).** Order: overdue tasks, all-day events, then timed items
  by start (an event running across "now" is marked current; one already ended today is dimmed but
  still listed), then "anytime" tasks. Events spanning midnight appear on every day they cover.
  The response has today's items and `tomorrow_preview` (the first 3 items of the next day)
  as separate lists.
- **Weather.** The weather source stores only the current observation (temperature, wind, a weather
  code that the page turns into a condition word); there is no forecast. The weather note shows on
  today only and is hidden on other days. A forecast is a later follow-up, not part of this work.
- **Recurring tasks.** Completion uses Todoist's close call, which advances a recurring task to its
  next due date and finishes a normal one. Either way the item leaves today's timeline; the
  recurring one reappears on its next day after the hub's next sync. The endpoint stores no completion
  state, so there is nothing to be "idempotent" about: a task id the hub no longer holds returns 404
  and the page treats 404 on a tap as "already done" and simply removes the item.
- **Routes.** The app has no `/` route today, so the front end can own `/` and unknown paths.
- **Home Assistant removal** is the first delivery of the plan (#162), see "Home Assistant".

## Open questions

None blocking.

## Target devices (answered by the owner)

An iPad Air (Safari), a Lenovo Tab M10 Plus 10.3" (Android tablet, Chrome; likely an older Android
version, not verified) and, for some uses, a Lenovo X1 laptop (desktop browser, mouse and
keyboard, maybe touch). Consequences, as my calls: the build targets a conservative baseline
(roughly Safari 15+/iPadOS 15+ and Chrome 90+, plain ES2020 output, no cutting-edge CSS without a
fallback); the layout must work in landscape on both a 16:10 screen (the Lenovo tablet) and the
iPad's squarer ratio, and degrade to a single column in portrait and on a phone; the end-to-end
smoke test runs in Chromium and WebKit; swipe uses pointer events with visible previous/next
buttons as the fallback, and the mouse works on the laptop. Because the Android tablet's browser
may be old, the exact minimum versions are verified on the real devices during the first front-end
issue, before more screens are built.

## Risks

Risks to watch: first Node toolchain in this repo (CI and Docker build time, the
Dockerfile's `python:3.15-slim` stage), and the Todoist write API behaviour for recurring tasks
(completing one should advance it, not delete it; verify against the real API).

## Source pages and the Sources row

Later addition: the Day screen ends with a quiet Sources row of pills, one per enabled source page
(`#/s/<id>`), fed by `GET /sources/badges` (issues #341, #356 to #359). Pills are links on a paper
background with a hairline border; stale ones are dashed and muted, failing ones carry an accent dot.
The row is hidden when no badge is enabled or the request fails. How to add a page:
[web/README.md](../../../web/README.md#add-a-source-page).

