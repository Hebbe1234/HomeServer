# Movable Sections, Stage 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (Sonnet and Haiku subagents, as the owner chose for stage 1). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every card on Admin, Backlog, Inbox, Access, Night shift, Engine room, Meals, Shipped log and Media can be moved, with mini, medium and full views.

**Architecture:** As in stage 1: catalog sections drawn by `LayoutPage`. New here: one shared admin token state, shared state for pages whose cards act on each other (ideas, tasks, media filters), and failure reporting per section.

**Tech Stack:** React 19, TypeScript, Vitest, Playwright. No backend change except a read-only fresh-start preview. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-29-movable-sections-design.md`. Rules for sections: `docs/sections.md`. Issue: #1904.

## Global Constraints

- All constraints of stage 1 and every rule in `docs/sections.md` apply (Chrome 83, private sections, hand-written minis, polling, copies that agree, no side effects in `use()`).
- Each page looks and behaves as before until the owner moves something. Page addresses stay.
- `private` follows what guests are meant to see today. Public: `shipped-log`, `meals-*`, and on Media the library itself (media-finder, media-hero, media-local-movies, media-local-series, media-storage-view). Everything else is private, also pages a guest could open by address before.
- A section that needs the admin token never shows a token form away from its own page: it says "Unlock in Admin" with a link.
- One PR per task, on current master, deployed in batches. #1904 stays In Progress on the board so the autopilot does not take it.

## Review Focus

- The token is rejected while Admin sections sit on three pages: all lock at once and none loops on 401 (Task 1, `a rejected token locks every section once`).
- An idea is approved in a mini-adjacent copy while the All ideas list is open elsewhere: no double approval (Task 4, `one decision reaches the hub once with two copies`).
- The engine feed sits on a home page left open for weeks: it must not poll every 5 s there (Task 3, `polls once a minute away from its own page`).
- "While you were away" details placed on home must not mark everything as seen just by being drawn (Task 3, `only its own page marks as seen`).
- A media search typed on the Media page must not blank a watchlist row placed on home (Task 5, `filters stay on the Media page`).

## Sections

| Page | Sections, in today's order |
|---|---|
| `inbox` | inbox-queue |
| `backlog` | backlog-add, backlog-queue |
| `access` | access-sessions, access-feed, access-tokens, access-exposure |
| `engine` | engine-feed, engine-lamps, engine-vitals |
| `meals` | meals-week, meals-grocery |
| `shipped` | shipped-log |
| `away-details` | away-shipped, away-records, away-hiccups |
| `away` | away-settings |
| `admin` | idea-review, idea-list, idea-add, box-pet, field-warnings, facts-ledger, dead-series, dead-cards, wish-gaps, papercuts, tap-tags, pruning-review, idea-autopsy, retyped, circle-people, unblock-desk, ship-clock, taste-ledger, admin-more, admin-token |
| `media` | media-finder, media-hero, media-local-movies, media-local-series, media-series-lists, media-streaming, media-watchlist, media-year, media-watched, media-contrarian |
| `media-storage` | media-leaving, media-storage-view |

Together 49 new sections. Parcels is already converted (#1907).

---

### Task 1: Shared ground

**Files:** Modify `sections/types.ts`, `SectionHost.tsx`, `LayoutPage.tsx`, `api/admin.ts`; create `sections/adminToken.ts`, tests. Backend: `api/fresh_start.py`.

**Produces:**
- `SectionState.failed?: boolean`: the request failed and there is nothing to show. In full view on a page the host shows "Could not load <label>"; mini and medium stay quiet unless "Always show" is on. Use it in `parcels-list`, which lost its error text in #1907.
- `useAdminToken(): { token: string | null; notice: string | null; save(t: string): void; reject(): void; forget(): void }`, one store for the whole app, also across browser tabs.
- `SectionMeta.needsToken?: true`: without a token the host shows "Unlock in Admin" and does not run the section.
- `SectionMeta` areas get `usePageArea(): AreaId | null`, so a section knows whether it is on its own page.
- `LayoutPage` takes `extra?: ReactNode` for the header (Admin keeps its "Arrange pages" link there, not movable).
- `GET /fresh-start?preview=true` returns the offer without storing it; used when `useInPreview()` is true.
- An all-private page that waits for guest status shows its back link.

- [ ] Failing tests: `a rejected token locks every section once`; `saving a token unlocks every section`; `a failed section says so only on a page`; `usePageArea is null on #/x`; `preview does not store the offer` (pytest). Implement. Run affected tests, typecheck, lint.

### Task 2: Inbox, Backlog, Access

**Files:** `sections/inbox/`, `sections/backlog/`, `sections/access/`; delete the three pages; move their tests.

- Inbox: start from the uncommitted work in `worktrees/1904` (read it, do not change it there). Keys T, A and D work only in the full view on the Inbox page, never on home.
- Backlog: both sections share one task list store; added, cancelled and undo messages show in `backlog-queue`.
- Access: each section loads only its own data; "needs sign-in" is shown per section. Revoking asks first, as today.
- [ ] Per section: mini, medium, full, not relevant, failed, and two copies. Port the page tests. Implement. Run.

### Task 3: Engine room, Meals, Shipped log, Night shift

**Files:** `sections/engine/`, `sections/meals/`, `sections/shipped/`, `sections/away/`; delete the five pages.

- Engine: 5 s polling (15 s at night) only on its own page; elsewhere once a minute. One shared request for lamps and vitals. Night dimming stays on the page.
- Meals: both sections share the week; the week follows the date on screens that stay open past Sunday. `meals-grocery` keeps "Send to Todoist".
- `shipped-log` full lists all weeks; medium the last two; mini the week's name and count.
- Away: marking as seen happens only on the `away-details` page. Settings apply to every copy at once.
- [ ] Tests as in Task 2, plus the two from Review Focus. Implement. Run.

### Task 4: Admin

**Files:** create `sections/admin/` (one file per section), `sections/admin/ideas.ts` (the state now inside `AdminPage`: list, optimistic changes, decision queue, partial approvals, undo); delete `AdminPage.tsx`.

- Move the idea logic unchanged into one store used by idea-review, idea-list, idea-add and admin-token. Every existing `AdminPage.test.tsx` case must pass against it, in particular undo order and partial approvals.
- Keys A, R and P work only in `idea-review` in full view on the Admin page.
- The other panels keep their component. Their one-line fold status becomes the mini's first line, so load the data in a hook that both use.
- `admin-more` holds the three links at the bottom. `admin-token` holds undo and forget token.
- Without a token the Admin page shows the token form above the sections, as today.
- [ ] Two subagents in turn: first the idea store and its sections, then the panels. Tests as above. Implement. Run.

### Task 5: Media

**Files:** create `sections/media/`, `sections/media/library.ts` (shared loading) and `filters.tsx` (a context that exists only on the Media page); delete `MediaPage.tsx`.

- `media-finder` holds search, type, genre and the results. While it filters, the rows on the Media page hide, as today; rows on other pages never see the filter.
- The film and series dialogs open from any row on any page.
- Browse and Storage become two pages with the same addresses; the Browse and Storage buttons stay at the top of both and are not movable.
- Guests keep seeing only the library rows on the Media page. The film and series lists are private.
- [ ] Tests as above, plus `filters stay on the Media page`. Implement. Run.

### Task 6: Deliver

- [ ] Compare old and new with live data at tablet and phone size, and in Chromium 83.
- [ ] Whole-branch review by Sonnet, one fix round, merge, deploy (including #1907, which is merged but not deployed), check the live site.
- [ ] Close #1904, remove `worktrees/1904` once its Inbox work is in, plan stage 3 (#1905).
