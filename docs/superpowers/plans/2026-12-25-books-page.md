# Books Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the StoryGraph books (`GET /books`) on a Books source page.

**Architecture:** A typed fetch client plus one page registered as a source page, mirroring `FilmsPage.tsx` and reusing `SourcePage` and the `lib-*` classes. No backend change.

**Tech Stack:** React, TypeScript, vitest and Testing Library (web/), GitHub wiki.

**Spec:** `docs/superpowers/specs/2026-12-25-books-page-design.md`

## Global Constraints

- Source id `storygraph`, page label `Books`.
- Request `/books?days=365`; 15 s timeout like `fetchFilms`.
- Local checks only (no Actions): `tsc`, `eslint`, vitest on the touched files.

## Review Focus

- `/books` answers 404 (never imported): show the empty state "No books imported yet", not the error state.
- A book with no authors or no rating: no empty separator, no stars.
- Currently reading empty but finished non-empty (and the reverse): each section renders only when it has entries.
- Network failure or malformed body: the error state from `SourcePage`.
- Same title listed twice in one section: shown once (guards stale duplicate rows until cleanup).

---

### Task 1: Books page

**Files:**
- Create: `web/src/api/books.ts`, `web/src/pages/BooksPage.tsx`, `web/src/pages/BooksPage.test.tsx`
- Modify: `web/src/main.tsx` (add `import "./pages/BooksPage";` beside the FilmsPage import)

**Interfaces:**
- Produces: `interface Book { title: string; authors: string[]; rating: number | null; finished: string | null }`, `interface Books { currently_reading: Book[]; recently_finished: Book[]; average_rating: number | null; as_of: string }`, `fetchBooks(signal?: AbortSignal): Promise<Books | null>` (null on HTTP 404, throws on other failures or a malformed body), `BooksView({ books, now }: { books: Books; now: Date })`, `BooksPage()`.

- [ ] **Step 1: Write failing tests** in `BooksPage.test.tsx` (data helper like FilmsPage.test.tsx): `renders currently reading and finished with authors, date and stars` (uses `stars` from FilmsPage); `omits stars and author separator when missing`; `hides an empty section`; `shows one entry when the same title and authors repeat`; `shows the empty state on 404` (mock `fetch` → `{ok:false,status:404}`, expect text "No books imported yet"); `shows the error state on a network failure` (expect role alert).
- [ ] **Step 2:** Run `cd web && npx vitest run src/pages/BooksPage.test.tsx`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement** `api/books.ts` (copy the `fetchFilms` structure and `isBooks` guard checking both arrays and `as_of`) and `BooksPage.tsx`: `BooksView` renders `SourcePage label="Books"` with a `lib-summary` line "N book(s) finished in the last year, average X.XX of 5" (average omitted when null), then sections "Currently reading" and "Finished" using `lib-section`/`lib-list`/`lib-item`; finished dates via `formatDate`; dedupe by `title|authors` inside each section. `BooksPage` fetches in an effect (abort on unmount), 404 → `SourcePage empty emptyText="No books imported yet"`, failure → `error`. End with `registerSourcePage({ id: "storygraph", label: "Books", Page: BooksPage })`.
- [ ] **Step 4:** Re-run the vitest command. Expected: PASS. Then `npx tsc --noEmit` and `npx eslint src/api/books.ts src/pages/BooksPage.tsx src/pages/BooksPage.test.tsx`. Expected: no output.
- [ ] **Step 5:** Run `npx vitest run src/App.nav.test.tsx src/pages/registry.test.ts` to confirm registration did not break navigation tests. Expected: PASS.
- [ ] **Step 6: Commit** `git add web docs && git commit -m "Books page for StoryGraph (#<issue>)"` with the Co-Authored-By trailer.

### Task 2: Wiki and PR

- [ ] **Step 1:** Create GitHub issue "Show StoryGraph books in the web app" (via `~/…/scratchpad/gh.sh`) and use its number in the commit and PR.
- [ ] **Step 2:** Update the wiki page "StoryGraph" with one paragraph: the Books page (`#/storygraph`) shows currently reading and the last 365 days of finished books.
- [ ] **Step 3:** Push `books-page`, open the PR (`Closes #<issue>`, list the local checks run), squash-merge. Deploy needs the owner's approval (the earlier deploy attempt was denied): ask before running it.
