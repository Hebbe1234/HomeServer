# Lean home page with topic subpages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Day screen loads only clock, weather, search, brief, timeline and one attention line (about 5 requests); every other card moves to a lazily loaded topic page.

**Architecture:** Fix the 8 s `/rhythms/overdue` first. Add a server-side `GET /attention` so urgency is decided in one request. Add `#/t/<topic>` routes (code-split with `React.lazy`) and move the cards one topic at a time, removing their hooks from `DayScreen`.

**Tech Stack:** Python 3.12 / FastAPI / SQLAlchemy / pytest (run with uv); React 19 + TypeScript + Vite + vitest + Playwright (Node 22 in `~/.local/node/bin`).

**Spec:** `docs/superpowers/specs/2026-12-11-home-subpages-design.md`

## Global Constraints

- TDD; one branch + PR per task off `master`; squash-merge; no GitHub Actions: run only the relevant checks locally (`uv run pytest <files>`, `uv run ruff check`, `uv run mypy`, `npm test -- <file>`, `npm run typecheck`, `npm run lint`) and deploy manually (`sudo -u homeserver-runner deploy.sh`).
- Cards move, they are not redesigned: same components, same copy, same CSS class names (`slot`, `data-slot`).
- Guest mode: cards for which `isPrivateCard(id)` (`web/src/sensitivity.ts`) is true stay hidden on topic pages and absent from `/attention`.
- Urgent items never disappear: birthday within 1 day, almanac within `ALMANAC_URGENT_DAYS` (7), re-entry `before`/`back`, arr disk warning, welfare `nudge`.
- First page never blocks on `/attention` or any topic data.
- Verify the branch (`git branch --show-current`) before every commit; push explicitly.

## Review Focus

- One `/attention` source raising (e.g. arr down) must not drop the others or return 5xx.
- Guest mode on: private items (birthday, welfare, rhythms, ...) must not appear in `/attention` or on topic pages.
- Unknown topic id (`#/t/nope`) shows the not-found page, not a blank screen.
- Opening a topic URL directly (cold load, refresh) works without visiting `#/` first.
- A failed lazy chunk load (offline, or just after a deploy) shows a "Could not load this page, reload" message instead of a white screen.

## File Structure

- `src/homeserver/history.py` (modify): linear-time `completions_from_snapshots`.
- `src/homeserver/api/attention.py` (create): `GET /attention`.
- `web/src/api/attention.ts`, `web/src/hooks/useAttention.ts`, `web/src/components/AttentionLine.tsx` (create).
- `web/src/route.ts` (modify): `topic` route.
- `web/src/pages/topics.ts` (create): topic registry (id, label, lazy page).
- `web/src/pages/topics/{Home,Outdoors,Me,Upkeep}Topic.tsx` (create): one per topic.
- `web/src/components/TopicLinks.tsx`, `web/src/pages/TopicRoute.tsx`, `web/src/hooks/useGuest.ts` (create).
- `web/src/App.tsx` (modify): shrinks to the first page.

---

### Task 1: Baseline measurement

**Files:** none in the repo (script lives in the scratchpad; numbers go in PR descriptions).

**Interfaces:** Produces: the "before" numbers (request count, time to timeline visible, `/rhythms/overdue` time) quoted in Task 2's and Task 10's PRs.

- [ ] **Step 1:** Write `measure-home.mjs` in the scratchpad: Playwright (`LD_LIBRARY_PATH=$HOME/pwlibs/root/usr/lib/x86_64-linux-gnu`) opens `http://10.0.0.183:8000/`, counts requests to the hub, and records the ms until the timeline element is visible and until `networkidle`. Run 3 times, keep the median.
- [ ] **Step 2:** Run it; record the three numbers. Expected: about 34 requests; `networkidle` dominated by `/rhythms/overdue` (about 8 s).

### Task 2: Make `/rhythms/overdue` fast

**Files:**
- Modify: `src/homeserver/history.py` (`completions_from_snapshots`)
- Test: `tests/unit/test_history.py`, `tests/integration/test_rhythms_api.py`

**Interfaces:** Consumes: `completions_from_snapshots(snapshots: list[tuple[datetime, list[dict[str, Any]]]]) -> list[Completion]` (signature unchanged). Produces: same output, linear time.

- [ ] **Step 1: Profile.** Build 2,000 synthetic snapshots of 150 tasks and run `cProfile` over `get_overdue_rhythms` against a seeded test DB. Confirm `completions_from_snapshots` dominates (it rebuilds `set().union(*ids[n+1:])` per snapshot, quadratic). If another function dominates, fix that one instead and say so in the PR.
- [ ] **Step 2: Failing tests** in `tests/unit/test_history.py`: `test_completions_unchanged_on_random_snapshots` (a copy of the old implementation kept in the test as `_reference`, compared on 50 seeded random snapshot sets, including tasks that reappear later); `test_completions_scale_linearly` (3,000 snapshots × 100 tasks finishes in under 2 s).
- [ ] **Step 3:** Run them; the scale test fails. Expected: FAIL (timeout/assert).
- [ ] **Step 4:** Implement: walk snapshots from the end, keeping one running `later` set updated incrementally, instead of recomputing the union per index. Output order must stay "by completion time, then task id".
- [ ] **Step 5:** Run `uv run pytest tests/unit/test_history.py tests/unit/test_completion_history.py tests/unit/test_rhythms.py tests/integration/test_rhythms_api.py -q`. Expected: all pass.
- [ ] **Step 6:** `uv run ruff check src tests && uv run mypy src`, then PR, merge, deploy, and re-time `curl -w %{time_total} http://10.0.0.183:8000/rhythms/overdue`. Expected: under 1 s. If still over 1 s, add a 5-minute in-process cache of `get_overdue_rhythms` keyed by day and invalidated by `mute_rhythm`/`unmute_rhythm`, with a test for both.

### Task 3: `GET /attention`

**Files:**
- Create: `src/homeserver/api/attention.py`; Modify: `src/homeserver/main.py` (include router next to `reentry_router`)
- Test: `tests/integration/test_attention_api.py`

**Interfaces:**
- Consumes: `build_reentry(repo, settings, clock) -> ReentryOut`, `build_almanac(repo, entries, clock, days) -> AlmanacOut`, the upcoming-birthdays and arr-shelf logic in `api/birthdays.py` / `api/arr*.py`, and welfare `_status(request, repo)` in `api/welfare.py`. Reuse their builders; do not duplicate the urgency rules. Guest state: the same server-side flag `/today` reports as `guest`.
- Produces: `class AttentionItem(BaseModel): id: str; text: str; topic: Literal["home","outdoors","me","upkeep"]`, `class Attention(BaseModel): items: list[AttentionItem]` (most urgent first), `def build_attention(request: Request, repo: Repository) -> Attention`, route `GET /attention`. `id` values: `birthday`, `almanac`, `reentry`, `arr-disk`, `welfare`.

- [ ] **Step 1: Failing tests:** `test_attention_empty_when_nothing_urgent`; `test_attention_birthday_tomorrow` (item `id=="birthday"`, `topic=="me"`); `test_attention_almanac_due_in_7_days_but_not_8`; `test_attention_reentry_before`; `test_attention_one_source_failing_keeps_others` (monkeypatch the almanac builder to raise; birthday item still returned, status 200); `test_attention_guest_mode_drops_private_items` (birthday and welfare absent, reentry rule per `isPrivateCard`).
- [ ] **Step 2:** Run `uv run pytest tests/integration/test_attention_api.py -q`. Expected: FAIL (404).
- [ ] **Step 3:** Implement `build_attention`: each source in its own `try/except Exception` that logs and skips; `text` is a short plain sentence (reuse the existing card line where one exists); order: reentry, welfare, birthday, almanac, arr-disk.
- [ ] **Step 4:** Run the tests, ruff, mypy. Expected: pass. Add `/attention` to the home-screen wiki page if one exists (`gh api` the wiki repo; owner rule: wiki per source).
- [ ] **Step 5:** PR, merge, deploy.

### Task 4: Attention line on the Day screen

**Files:**
- Create: `web/src/api/attention.ts` (`fetchAttention(signal?: AbortSignal): Promise<AttentionItem[]>`), `web/src/hooks/useAttention.ts` (`useAttention(): AttentionItem[] | null`, polled with `usePolled`, 5 min), `web/src/components/AttentionLine.tsx` (`AttentionLine({ items }: { items: AttentionItem[] | null })`, renders nothing for null/empty; first item as a link to `topicHref(item.topic)`, "+N more" when several)
- Modify: `web/src/App.tsx` (render under the brief); Test: `web/src/components/AttentionLine.test.tsx`, `web/src/App.status.test.tsx`

**Interfaces:** Consumes: `topicHref(id: TopicId): string` from Task 5 (stub it in `route.ts` here as `` `#/t/${id}` `` and let Task 5 own the parsing). Produces: `AttentionItem` type matching Task 3.

- [ ] **Step 1: Failing tests:** `renders nothing when null`; `renders nothing when empty`; `links the first item to its topic page`; `shows +1 more for two items`; in `App.status.test.tsx`, `attention request failing leaves the timeline visible`.
- [ ] **Step 2:** `npm test -- AttentionLine App.status` fails; implement; rerun; `npm run typecheck && npm run lint`. Expected: pass.
- [ ] **Step 3:** PR, merge.

### Task 5: Topic route, registry, links row, lazy loading

**Files:**
- Modify: `web/src/route.ts`, `web/src/App.tsx` (`Screen`)
- Create: `web/src/pages/topics.ts`, `web/src/pages/TopicRoute.tsx`, `web/src/components/TopicLinks.tsx`, `web/src/hooks/useGuest.ts`, four stub `web/src/pages/topics/*Topic.tsx`
- Test: `web/src/route.test.tsx`, `web/src/pages/TopicRoute.test.tsx`, `web/src/components/TopicLinks.test.tsx`

**Interfaces:**
- Produces: `type TopicId = "home" | "outdoors" | "me" | "upkeep"`; `Route` gains `{ kind: "topic"; id: string }` (a plain string, like `source`); `parseRoute("#/t/outdoors")` returns `{ kind: "topic", id: "outdoors" }` and `#/t/nope` returns `{ kind: "topic", id: "nope" }`; `TopicRoute` looks the id up in `TOPICS` and shows the not-found page when it is missing; `topicHref(id: string): string`; `TOPICS: { id: TopicId; label: string; load: () => Promise<{ default: ComponentType }> }[]` in `topics.ts`, labels "Today & home", "Outdoors", "Me", "Housekeeping"; `useGuest(): { guestOn: boolean; shown: (id: string) => boolean }` (uses the existing guest-mode API; add `fetchGuestMode` in `api/guestMode.ts` if there is no getter); `TopicPage` shell component with a back link to `#/`, a heading and children, and a per-page `useNoteBudget` is the topic page's own job.
- [ ] **Step 1: Failing tests:** `parseRoute` for `#/t/home`, `#/t/me/`, `#/t/nope`; `TopicRoute renders the not-found page for an unknown id`; `TopicRoute shows a retry message when the chunk fails to load` (mock `load` to reject); `TopicRoute shows the topic after a deep link with no prior visit to #/`; `TopicLinks renders four links with the right hrefs`; `Escape on a topic page goes back to #/` (extend `useEscapeToDay` use).
- [ ] **Step 2:** Run; expected FAIL. Implement with `React.lazy` + `Suspense` (fallback: the existing loading style) and an error boundary around it.
- [ ] **Step 3:** Render `<TopicLinks />` on the Day screen above `SourcesRow`. Rerun tests, typecheck, lint. Expected: pass.
- [ ] **Step 4:** PR, merge.

### Tasks 6 to 9: Move one topic each (same recipe)

Order: 6 Today & home, 7 Outdoors, 8 Me, 9 Housekeeping. Sequential, because each edits `App.tsx`.

| Task | Topic id | Cards (current `data-slot` / id) |
|---|---|---|
| 6 | `home` | prices, fuel, commute, pocket, pet, film-night, arr-shelf, shipped |
| 7 | `outdoors` | fresh-air, light, sun-patch, sky, nature, novelty, unusual, fjord, meter |
| 8 | `me` | garmin, welfare, checkin, wish, birthdays, quest, worth-it, rhythms, circle, library, week-margin, horizon, tripwires |
| 9 | `upkeep` | almanac, facts, graveyard, triage link, edition, night-shift, reentry card |

Stays on the first page: clock, weather, search, brief, day nav, timeline, tomorrow preview, hub banner, health note, source notes (uses the already-fetched `/today`, so no request), sources row (one cheap `/sources/badges` request; its pills are the way into the source pages), admin link, papercut button, topic links, attention line. (The spec listed source notes and the Sources row under Housekeeping; this plan keeps them on the first page because they are cheap and the Sources row is the only entry to the source pages.)

**Files per task:** Modify `web/src/App.tsx`, the topic's `web/src/pages/topics/<Name>Topic.tsx`; Test `web/src/pages/topics/<Name>Topic.test.tsx` plus the existing `App*.test.tsx` cases that mention these cards.

- [ ] **Step 1: Move tests first.** For each card in the topic, find its existing assertions in `App*.test.tsx` and copy them into `<Name>Topic.test.tsx` rendering `#/t/<id>`; add `guest mode hides the private cards on this page` and `does not request this topic's endpoints on #/` (fetch mock records paths).
- [ ] **Step 2:** Run; expected FAIL (page is a stub, and `#/` still requests them).
- [ ] **Step 3:** In `<Name>Topic.tsx` call the topic's hooks, build its `BudgetNote[]` for its cards only, call `useNoteBudget(notes, useEngagement())`, render the same JSX (`slot`/`TrackedCard` wrappers) with `shown(id)` from `useGuest()`. Delete those hooks, `budgetNotes` entries and JSX from `DayScreen`, and the now-unused imports.
- [ ] **Step 4:** `npm test`, `npm run typecheck`, `npm run lint`. Expected: all pass; removed assertions only where they moved.
- [ ] **Step 5:** Playwright smoke (`web/e2e`): opening `#/t/<id>` on the dev build shows at least one of the topic's cards or its empty state, no console errors. PR, merge.

### Task 10: Lock in the first page and measure

**Files:** Create `web/src/App.firstPage.test.tsx`; update the design doc's status.

- [ ] **Step 1: Failing test** `first page requests only the allowed endpoints`: render `<App />` at `#/` with a fetch mock; assert the set of requested paths is a subset of `/today /brief /weather/current /attention /server/health /sources/badges /ui-engagement /guest-mode` (+ search on typing) and has at most 8 entries.
- [ ] **Step 2:** Run; it passes only if Tasks 6 to 9 removed everything. Fix any straggler hook in `DayScreen` it reveals.
- [ ] **Step 3:** Deploy, rerun `measure-home.mjs` (Task 1). Expected: about 6 requests, timeline visible within about 1 s on the LAN, `networkidle` under 2 s. Put before/after numbers in the PR.
- [ ] **Step 4:** Mark the design doc "implemented", PR, merge, set the board item Done, save a memory note on the new home layout.
