# Adding a section to the web app

Every card is a **section** that the owner can move between pages on the Arrange page. A card never goes
straight into `App.tsx` or a page: it could then not be moved. `sections/guard.test.ts` fails if one does: it
follows every import from `App.tsx` and `pages/` (all but the catalog's lazy `load`) and holds each component
against a named list of page furniture. It cannot see markup written inside a listed file, so do not put a card
there either. Every page can be arranged. Code lives in `web/src/sections/`
(design: [movable sections](superpowers/specs/2026-12-29-movable-sections-design.md)).

## Catalog entry and three views

Add an entry to the `catalog.ts` of one folder (`front`, `home`, `outdoors`, `me`, `upkeep`, `dev`): `id`
(only `a-z`, `0-9` and `-`, at most 40; never rename it, saved arrangements use it), `label`,
`description`, `private`, default `area` (`null` starts in "Not shown") and `load`. The module's default
export is `defineSection({ use, Mini, Medium, Full })`. `use()` returns `data` and `relevant`; a section
with nothing to say draws nothing unless the owner chose "Always show".

* **Mini** (home sidebar): at most three short lines with the most important facts, written by hand, not a
  cut down card. Use real sentences from the hub in test fixtures, so that long text shows up in tests.
* **Medium** (home main column) and **Full** (any page, and `#/x/<id>`) may be the same component.

## Rules

* **Private or public.** `private` hides the section from guests. List the id in `web/src/sensitivity.ts`
  with the same answer.
* **`today: true`** in the entry if, and only if, the section calls `useTodayData()`.
* **Poll, never fetch once** (`usePolled`): screens stay open for weeks.
* **Copies must agree.** A section can be on screen several times. Keep what was answered or dismissed in
  `useAnswered` (`answered.ts`), or make the others reload with `useCopies` (`home/copies.ts`).
* **No side effects in `use()`.** It also runs for folded sections and in Arrange previews. A report that a
  view makes just by being drawn ("shown to the owner") must be left out when `useInPreview()` is true.
* **No fixed element ids** in the views (use `useId`): the same section can be drawn twice.
* **Chrome 83** (the owner's phone): no newer web APIs without a polyfill in `web/src/polyfills.ts`.

## Shared ground

* **A page word when the hub is down.** Read data through `shared(fetch)` (`shared.ts`) and give the page
  a `PageNotice` in `notices.ts` (label, how often it is asked, `shared().useOutcome()`, and an empty text
  only if no section says it). When requests fail after good ones for two polls or 15 minutes, whichever is
  longer, the notice says from when the data on the page is. After a change on the hub call `forget()`, so no copy takes an answer asked for before it.
* **`needsToken: true`** in the entry for a section that uses the admin token: without one the host shows
  "Unlock in Admin" and runs nothing. Read it with `useAdminToken()`; call `reject()` when the hub refuses it.
* **`usePageArea()`** is the area the section is drawn in (null on `#/x/<id>` and in previews), for what
  differs on its own page. `LayoutPage` takes `extra` (fixed, in the header) and `locked` (shown instead of
  the sections while there is no token).
  For a page with a look of its own it also takes `className`, `bodyClassName` (a box around the sections)
  and `footer` (fixed, under them).

* **Guests.** A page whose sections are all private, and `#/x/<private id>`, say that there is nothing to show
  while guest mode is on, without a title.

## Tests

Test the three views with data, without data and failing. `catalog.test.ts` also holds the list of
sections in their default order: add yours there. Run `npm test`, `npm run typecheck` and `npm run lint`.
