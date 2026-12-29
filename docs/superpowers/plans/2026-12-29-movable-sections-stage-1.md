# Movable Sections, Stage 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (chosen by the owner, with Sonnet and Haiku subagents). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner arranges the sections of home, the four topic pages, Dev and self-made pages by drag and drop.

**Architecture:** Each section is a module with one data hook and three views (mini, medium, full), listed in a catalog. The hub stores one versioned arrangement document. Pages draw areas from the arrangement merged with a default that equals today's site.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Postgres 16; React 19, TypeScript, Vite, Vitest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-29-movable-sections-design.md`

## Global Constraints

- Chrome 83 must work: no web API newer than that without a polyfill, and no reliance on flexbox `gap` for usability.
- Private sections are hidden in guest mode and while guest status is unknown.
- Mini is at most three short lines. Exception (call): a section whose default place is the sidebar keeps today's sidebar card as its mini.
- The default arrangement equals today's site.
- Saving needs the admin token (`X-Admin-Token`), like other admin actions.
- UI text is plain English in the current paper-light look. No em dashes in copy.
- Never edit the owner's main clone. Agents running in parallel do not commit; the controller commits.
- No GitHub Actions. Run only the checks a change can affect.

## Review Focus

- An older open tablet saves after a release added sections: the newer sections must survive (Task 2, `keeps placements it does not know`).
- Two devices save at once: the second gets a conflict and the current arrangement, not a silent overwrite (Task 1, `test_stale_base_is_409`).
- A private section is dragged to home while guests are present: it must not flash (Task 3, `hides private sections until guest status is known`).
- One section throws or its chunk fails to load: the rest of the page stays (Task 3, `a crashing section leaves its neighbours`).
- A drag ends outside every column or is cancelled by a phone call: nothing changes (Task 7, `a cancelled drag changes nothing`).

## Files

- `src/homeserver/api/layout.py`, `store/models.py`, `store/repo.py`, next free migration: storage and API.
- `web/src/sections/types.ts`: contracts. `layout.ts`: pure arrangement rules. `pages.ts`: page list.
- `web/src/sections/catalog.ts`: joins the group catalogs. `sections/<group>/catalog.ts` and `sections/<group>/index.tsx`: metadata and views for `front`, `home`, `outdoors`, `me`, `upkeep`, `dev`.
- `web/src/sections/PageData.tsx`, `SectionHost.tsx`, `Area.tsx`, `LayoutPage.tsx`: rendering.
- `web/src/api/layout.ts`, `web/src/hooks/useLayout.ts`: talking to the hub.
- `web/src/pages/ArrangePage.tsx`, `web/src/arrange/useDrag.ts`: the Arrange page.

---

### Task 1: Store the arrangement on the hub

**Files:** Create `src/homeserver/api/layout.py`, migration `00NN_ui_layout.py` (next free number on `origin/master`), `tests/integration/test_layout_api.py`. Modify `store/models.py`, `store/repo.py`, `main.py`.

**Interfaces, produces:**
- Table `ui_layout`: `version` int identity primary key, `base_version` int null, `doc` JSONB, `created_at` timestamptz.
- `GET /ui/layout` -> `{"version": int|null, "doc": Doc|null, "can_undo": bool}`; all null/false when nothing is saved.
- `PUT /admin/layout` `{"base_version": int|null, "doc": Doc}` -> same shape. `POST /admin/layout/undo` `{"base_version": int}` -> same shape. 409 when `base_version` is not current or there is nothing to undo. Both use `admin_guard` as in `api/taste.py`.
- `Doc` = `{"pages": [{"id","label","button": bool,"custom": bool}], "areas": {area_id: [{"section","always": bool,"placed": bool}]}, "known": [section_id]}`. `extra="forbid"`.
- Limits: ids match `^[a-z0-9][a-z0-9:_-]{0,59}$`; labels are trimmed, 1 to 40 characters; at most 60 pages, 100 areas, 300 placements per area, 1000 known.

- [ ] Write failing tests: `test_empty_hub_has_no_layout`; `test_save_then_read_returns_the_doc`; `test_stale_base_is_409` (second PUT with the first base; the stored doc is unchanged); `test_undo_restores_previous_then_default` (save A, save B, undo gives A, undo gives `version` null); `test_undo_with_nothing_saved_is_409`; `test_wrong_token_is_401`; `test_no_admin_token_configured_is_404`; `test_same_section_twice_in_one_area_is_422`; `test_duplicate_page_id_is_422`; `test_bad_id_and_blank_label_are_422`; `test_only_last_50_versions_are_kept` (after 55 saves there are 50 rows, and undo stops with 409 at the oldest kept row instead of jumping to the default).
- [ ] Run them: they fail with 404.
- [ ] Implement. Take `LOCK TABLE ui_layout IN EXCLUSIVE MODE` before comparing versions. Undo deletes the newest row and is allowed only if its `base_version` is null or still stored. Audit each write through `repo.add_audit` if that signature allows no issue number; otherwise skip the audit.
- [ ] Run the tests, `ruff check`, `ruff format --check` and `mypy` on the touched files: all pass. `alembic heads` shows one head.

### Task 2: Section contracts and arrangement rules

**Files:** Create `web/src/sections/types.ts`, `layout.ts`, `pages.ts`, `layout.test.ts`.

**Interfaces, produces:**

```ts
// types.ts
export type View = "mini" | "medium" | "full";
export interface SectionState<T> { data: T | null; relevant: boolean; urgent?: boolean } // data null: no answer yet
export interface ViewProps<T> { data: T; always: boolean }
export interface SectionModule<T> {
  use: () => SectionState<T>;
  Mini: ComponentType<ViewProps<T>>; Medium: ComponentType<ViewProps<T>>; Full: ComponentType<ViewProps<T>>;
}
export function defineSection<T>(m: SectionModule<T>): AnySection; // AnySection = SectionModule<any>, the one place `any` is allowed
export interface SectionMeta {
  id: string; label: string; description: string; private: boolean;
  area: AreaId | null;      // default place; null starts in "Not shown"
  folds?: boolean;          // takes part in the note budget, as today
  today?: boolean;          // reads useTodayData()
  load: () => Promise<{ default: AnySection }>;
}
// layout.ts
export type AreaId = string; // "front:side", "front:main", or a page id
export interface Placement { section: string; always: boolean; placed: boolean }
export interface PageEntry { id: string; label: string; button: boolean; custom: boolean }
export interface LayoutDoc { pages: PageEntry[]; areas: Record<AreaId, Placement[]>; known: string[] }
export function viewFor(area: AreaId): View; // front:side mini, front:main medium, otherwise full
export function defaultLayout(catalog: SectionMeta[]): LayoutDoc;
export function mergeLayout(saved: LayoutDoc | null, catalog: SectionMeta[]): LayoutDoc;
export function moveSection(doc: LayoutDoc, section: string, from: AreaId | null, to: AreaId | null, index: number): LayoutDoc;
export function addCopy(doc: LayoutDoc, section: string, to: AreaId): LayoutDoc;
export function setAlways(doc: LayoutDoc, area: AreaId, section: string, always: boolean): LayoutDoc;
export function addPage(doc: LayoutDoc, label: string): { doc: LayoutDoc; id: string }; // "c-" + slug, made unique
export function updatePage(doc: LayoutDoc, id: string, change: Partial<Pick<PageEntry, "label" | "button">>): LayoutDoc;
export function movePage(doc: LayoutDoc, id: string, delta: -1 | 1): LayoutDoc;
export function deletePage(doc: LayoutDoc, id: string): LayoutDoc; // custom pages only
export function resetPage(doc: LayoutDoc, id: string, catalog: SectionMeta[]): LayoutDoc;
export function notShown(doc: LayoutDoc, catalog: SectionMeta[]): string[];
// pages.ts
export interface BuiltinPage { id: string; label: string; href: string; button: boolean; movable: boolean }
export const BUILTIN_PAGES: BuiltinPage[];
export function pageHref(id: string): string; // custom pages use topicHref
```

`BUILTIN_PAGES`: `home` "Today & home", `outdoors`, `me`, `upkeep` "Housekeeping" (buttons on, movable), `media` (button on, not movable), `github` "Dev" (button off, movable), then every other page in `route.ts` and `pages/index.ts` that has its own address (button off, not movable). The front page is not in the list.

- [ ] Write failing tests, one behaviour each: default order equals catalog order; unknown saved ids are kept in the document (`keeps placements it does not know`); a section missing from `known` lands in its default area after its nearest preceding default neighbour, otherwise last; a section in `known` with no placement stays not shown; new built-in pages are appended; `moveSection` removes the source, sets `placed`, keeps `always`, clamps the index, handles a downward move within one area, and merges into an existing copy in the target; `to: null` removes only that copy; `addCopy` twice adds one; `deletePage` refuses built-in pages and its only-here sections show up in `notShown`; `addPage("Køkken!")` gives a valid id and a second one differs; every operation unions the catalog-known ids into `known` and never mutates its input; `resetPage("front")` resets both front areas.
- [ ] Run `npx vitest run src/sections`: fails. Implement as pure functions. Run again: passes. `npm run typecheck` passes.

### Task 3: Draw areas from the arrangement

**Files:** Create `PageData.tsx`, `SectionHost.tsx`, `Area.tsx`, `LayoutPage.tsx`, `api/layout.ts`, `hooks/useLayout.ts` and tests beside them. Modify `route.ts` and `styles.css`.

**Consumes:** Task 1 API, Task 2 types. **Produces:**

```ts
// PageData.tsx: one clock, guest poll and /today poll per page, shared by its sections
export function PageData(p: { needsToday: boolean; children: ReactNode }): ReactElement;
export function useSectionNow(): Date;
export function useSectionGuest(): { known: boolean; guestOn: boolean; toggle: (on: boolean) => Promise<void> };
export function useTodayData(): UseToday;                                      // nulls when needsToday is false
export function useDay(): { offset: number; setOffset: (n: number) => void };  // 0 outside the front page
// hooks
export function useLayout(): { doc: LayoutDoc; version: number | null; canUndo: boolean; source: "hub" | "device" | "default" };
export function LayoutProvider(p: { catalog: SectionMeta[]; children: ReactNode }): ReactElement;
export function useLayoutActions(): { save(doc: LayoutDoc): Promise<void>; undo(): Promise<void> };
// components
export function Area(p: { area: AreaId; foldable?: boolean }): ReactElement;
export function LayoutPage(p: { id: string }): ReactElement;   // title, back link, Area
export function SingleSection(p: { id: string }): ReactElement; // #/x/<id>, full view, always on
```

Rules: poll the layout every 60 s and when the page becomes visible; keep the last document in `localStorage` `homeserver.layout`; use hub, then device copy, then default. On 409, reload and reject with a message. `SectionHost` keeps today's markup (`<div className="slot" data-slot={id}><TrackedCard id={id}>`), has an error boundary, and loads modules once through a cached `lazy`. It renders nothing if data is null or not relevant; with `always` it shows the label and "No data yet" or "Nothing right now". A mini gets an "Open" link to `#/x/<id>` unless its view already contains a link or button. Sections after the sixth in an area wait for an `IntersectionObserver` with an 800 px margin, behind a 4rem placeholder, or load at once where that API is missing. `foldable` applies `useNoteBudget` to sections with `folds` and `placed: false`; engagement is requested only then. Add the route kind `{ kind: "section"; id: string }`.

- [ ] Write failing tests with a small fake catalog: `picks the view from the area`; `hides private sections until guest status is known`; `a crashing section leaves its neighbours`; `always shows Nothing right now`; `a section in no area loads nothing`; `falls back to the device copy, then the default`; `a conflict reloads the current arrangement`; `never folds a section placed by hand`; `asks for today once for three sections`; `an unknown section id shows not found on #/x`.
- [ ] Run, implement, run again. Typecheck and lint pass.

### Task 4: Convert the sections

One subagent per group, in parallel, each owning only `web/src/sections/<group>/`. Existing card components stay in place and are reused. If a card hides itself by weekday or hour, add an optional `force?: boolean` prop to it and pass `always`.

**Consumes:** `defineSection`, `SectionMeta`, the `PageData` hooks. **Produces:** `export const <group>Catalog: SectionMeta[]` in today's order. Each `load` imports its own file, `./<Name>Section`, so chunks stay separate.

| Group | Default area | Section ids, in order |
|---|---|---|
| front | `front:side` | clock, weather, price, library, parcels, checkin |
| front | `front:main` | standing-orders, search, brief, attention, fresh-start, guest-chip, timeline, tomorrow-preview, page-buttons, sources, admin-links, source-notes |
| front | none | wish-add |
| home | `home` | pocket, sealed, commute, detour, film-night, arr-shelf, stockpile, shipped, meals, home-more |
| outdoors | `outdoors` | fresh-air, light, bridge-day, nature, novelty, unusual, fjord, meter, sky |
| me | `me` | tripwires, week-margin, garmin, welfare, wish, birthday, horizon, worth-it, rhythms, circle |
| upkeep | `upkeep` | night-shift, reentry, triage, almanac, facts, graveyard, dark-launches |
| dev | `github` | dev-counts, dev-history, claude-usage, agent-yield |

View rules:
- `use()` moves the section's existing hook and its existing visibility condition out of the page. `relevant` is that condition, `urgent` the page's existing urgent rule, `folds` whether the page lists it in `budgetNotes`.
- Full is today's card. Medium is today's card when that is already short; otherwise the most useful part plus a link to the full view. Mini is written by hand with the most important facts, using the shared class `mini-section` with `mini-title` and `mini-line`.
- Actions such as "Got it" stay in medium and full. A mini keeps an action only when it is the whole point of the section: checkin, welfare, guest-chip, search, wish-add.
- `private` equals `SENSITIVITY` in `sensitivity.ts` for ids listed there. New ids: timeline, tomorrow-preview, admin-links, sources, dark-launches and wish-add follow today's guest behaviour; the timeline itself is public and shows `GuestFace` to guests; clock, page-buttons, guest-chip, attention (it filters its own items) and the dev sections are public.
- `shipped` full and medium with `always` show the latest week on any day, even after "Got it", plus an "All weeks" link.
- `timeline` contains day navigation, swipe and arrow keys, task completion, item details and guest face, moved unchanged from `DayScreen`. brief, attention, fresh-start and checkin are relevant only at day offset 0.
- `page-buttons` lists pages with `button: true` in arrangement order. For guests it leaves out pages whose sections are all private.

- [ ] Each group: write a test file with, per section, `mini`, `medium` and `full` rendered with data, and `not relevant` where a condition exists. Port the existing page tests' expectations. Run: fails. Implement. Run `npx vitest run src/sections/<group>`: passes.
- [ ] Controller: write `catalog.ts`, plus `catalog.test.ts` checking unique ids, that `private` agrees with `SENSITIVITY`, that every `load()` resolves to all three views, and that all 59 ids above are present.

### Task 5: Switch the pages over

**Files:** Modify `App.tsx`, `pages/TopicRoute.tsx`, `pages/DevPage.tsx`, `components/TopicLinks.tsx`. Delete the four `pages/topics/*Topic.tsx` and `pages/topics.ts` once unused. Update the tests.

- [ ] `DayScreen` keeps the banners (hub unreachable, breaking news, server health), the evening triage auto-open and the two columns, and draws `front:side` and `front:main`. If `admin-links` is not on the front page, a fixed Admin link is shown at the bottom.
- [ ] Topic, Dev and custom pages draw `LayoutPage`. Custom pages live at `#/t/<id>`.
- [ ] `App.firstPage.test.tsx`: allow `/ui/layout` and `/guest-mode`, set `MAX_DISTINCT` to 19, and add `a section moved off home requests nothing there` (saved arrangement without `library`, so no `/library` request).
- [ ] Add the test `a custom page shows a button on home and its sections`.
- [ ] Run the full web suite, typecheck, lint and build. A changed expectation in an old test must be explained in the PR text.

### Task 6: First delivery

- [ ] Compare screenshots of home, the topics and Dev against the live site at tablet and phone sizes. Fix differences.
- [ ] Review, merge and deploy Tasks 1 to 5. Nothing should look different to the owner.

### Task 7: The Arrange page

**Files:** Create `pages/ArrangePage.tsx`, `arrange/useDrag.ts` and tests, `web/e2e/arrange.spec.ts`. Modify `route.ts` (`#/admin/arrange`), `App.tsx`, `AdminPage.tsx` (link in the header), `styles.css`.

**Produces:** `useDrag(onDrop: (d: { section: string; from: AreaId | null; to: AreaId | null; index: number }) => void)`, using pointer events, pointer capture on a handle with `touch-action: none`, `elementFromPoint`, and scrolling near the edges. No HTML5 drag and drop, no library.

- [ ] Write failing tests: columns for both front areas, every movable page and Not shown; unconverted pages listed as "Not movable yet"; the "Move to..." menu moves and saves; "Also show on..." adds a copy; "Always show" toggles; undo; "Reset this page"; create, rename, reorder, hide and delete a page; search shows where a section is; a lock marks private sections; tapping a section previews its three views; without a token the token form is shown; on a conflict the page says so and shows the current arrangement; `a cancelled drag changes nothing`.
- [ ] Implement. Apply a change on screen at once, save saves one at a time, and put the old arrangement back if a save fails.
- [ ] Playwright: drag `shipped` from Today & home to Dev with the mouse, and with touch events at phone size; the stubbed hub receives the expected document; reload shows it.
- [ ] Check the built page in a Chromium 83 build if one can be downloaded; otherwise scan the bundle for newer APIs and tell the owner the phone still needs a try.

### Task 8: Deliver

- [ ] Whole-branch review, fixes, merge, deploy, `/health` check, then try the live page.
- [ ] Update the wiki or docs page for the web app with how to add a section (three views and a catalog entry), so the hourly agents follow it. File issues for stages 2 and 3.
