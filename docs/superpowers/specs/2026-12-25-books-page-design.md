# Books page (StoryGraph) design

**Intent:** StoryGraph data (about 170 books, fetched hourly) is stored and served by `GET /books` but shown nowhere. The owner wants it visible.

**Goals:** a Books source page: currently reading, finished books (newest first, authors, date, stars), one-line summary (finished in the last year, average rating).
**Non-goals:** home-page card, backend changes, editing books.
**Anti-goal:** showing the same book twice (the source dedupe in #1685 fixes new data; stale rows are cleaned separately).

**Approaches:** (1) a source page registered like Films, reusing `SourcePage` and `/books` (chosen: smallest, matches the codebase); (2) a home-page card only (less room for a list); (3) a generic source-page renderer (over-built for one source).

**Decisions (mine):** page id `storygraph`, label "Books"; request `days=365`; 404 from `/books` renders the empty state; tests in vitest for normal, empty and stale; wiki page "StoryGraph" updated.
**Left to the builder:** exact markup and class names (reuse the `lib-*` classes from FilmsPage).
