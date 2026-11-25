# HomeServer web app

See the [root README](../README.md#web-app) for building, checks and the browser tests.

## Add a source page

A source page is a screen under `#/s/<id>` that the Day screen links to from a pill in the Sources row.

1. Backend: write a count function `(repo, settings, clock) -> int | None` (optional; `None` shows no number).
2. Backend: register the badge with `register_badge("<id>", "<Label>", count_fn)`. The `id` must equal the
   source name in the source registry, which also decides `enabled`, `stale` and `error`. Pass
   `entry="card"` if the Day screen links to the page from its own card instead of a pill.
3. Web: add `src/pages/<id>.tsx` that renders `<SourcePage label="..." ...>` (it gives the back link, the
   updated line and the stale, error and empty states).
4. Web: call `registerSourcePage({ id: "<id>", label: "...", Page, entry })` once, from that file, and import
   the file in `src/main.tsx`. Use `entry: "card"` there as well, so the row skips the pill.

The pill, its count and its stale or error look come from `GET /sources/badges`; nothing else needs wiring.
The browser tests use the fake page in `src/e2eFixtures.tsx` (built in only with `VITE_E2E_FIXTURES=1`).
