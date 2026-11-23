# Library loans and reservations: design

Status: draft, awaiting approval. Date: 2026-11-23. Issue: #125.

## Intent and why

Show the owner's status at the local library (Aalborg Bibliotekerne) in the
hub: what is borrowed and when it is due, what is ready to pick up, and how
many reservations exist. The point is to stop missing due dates, so the data
must be glanceable on a tablet tile and available to Claude (MCP) and the
daily brief (#20).

## Goals

- A `library` source that stores a snapshot of loans and reservations on a
  schedule, with history, like the Todoist source.
- `GET /library` and an MCP tool `get_library` answering: next due date, what
  is overdue, reservations ready now, reservations in total (ready + waiting).
- Stale data is always marked stale (existing `as_of` / `stale` pattern).
- Everything except the real login/fetch is built and tested without the
  library: the fetch sits behind a small `LibraryClient` interface.

## Non-goals

- Renewing loans, cancelling or making reservations (hub is read-only, per the
  main design's "no write-back in v1").
- Due-date reminders and notifications (#36, #20 build on `get_library` later).
- The Home Assistant tile itself. It follows once the HA frontend plan lands;
  this feature delivers the data it will read.
- Other libraries, several cards or family members.
- Fines and fees (cheap to add later; not asked for).

## Anti-goals (failure even if it "works")

- The CPR number or PIN appearing anywhere but the server's `.env`: not in the
  database, logs, `last_error` (which `source_status` and MCP expose), URLs,
  exception text, or test fixtures.
- Locking the owner's library card by retrying a wrong PIN.
- Hammering the library's site.
- Old loans shown as current with no stale flag.

## Constraints

- No documented public patron API was found. The Danish public libraries'
  Adgangsplatformen needs a client ID registered through DBC with the
  libraries' approval, which the owner does not expect to get.
- The owner logs in with CPR and PIN, so scripting the website login is
  plausible but undocumented, may break when the site changes, and may be
  against the library's terms (the owner accepts this for their own account).
- The client must be polite: a plain identifying User-Agent, no parallel
  requests, the fetch interval above, and no retry loops.
- Same source contract as the other sources: `Source` protocol, one `Record`
  per snapshot, settings via `HOMESERVER_*` env, `SecretStr` for secrets, source
  only registered when its settings are present.

## Approaches considered

- **A. Official Adgangsplatformen client.** Cleanest and supported, but needs
  the library's and DBC's approval. Rejected by the owner: they expect never to
  get that approval, so it is not pursued.
- **B. Script the website login (CPR + PIN) (chosen by the owner).** Works
  without permission; fragile and undocumented, isolated in one client module,
  failures show as stale.
- Built the same way either route: the hub side sits behind a `LibraryClient`
  interface, so known work (storage, queries, REST, MCP, config, secrets
  handling) is done and tested against a fake client, and the website client is
  one module. If the library ever offers an official route, it replaces that
  module only.
- Considered, not chosen: parsing the library's reminder emails. It avoids
  storing a CPR but only reports events ("due soon", "ready"), not full status,
  and needs mailbox access the hub does not have.

## Design

**Spike (throwaway, not committed).** A script run by the owner on the server
with CPR and PIN in environment variables. It logs in the way the website does,
fetches loans and reservations, and prints only counts and due dates. It
settles feasibility before the real client is written: what the login flow
needs (redirects, tokens, any extra step such as MitID or a captcha), and where
the loan data comes from (a JSON endpoint or HTML). If the login turns out to
need MitID or a captcha, the real client cannot be built; the hub side still
ships against the fake client and the feature stays disabled.

**Data.** Source `library`, kind `library_snapshot`, one record per fetch, whole
current state in the payload (a disappeared loan is simply absent from the next
snapshot; history stays in older snapshots).

```
{"loans": [{"id", "title", "due": "YYYY-MM-DD"}],
 "reservations": [{"id", "title", "state": "ready" | "waiting",
                   "pickup_by": "YYYY-MM-DD" | null}]}
```

**Client interface.** `LibraryClient.fetch() -> LibrarySnapshot` (typed
dataclasses). A `FakeLibraryClient` serves tests and local development. A
`LibraryAuthError` is distinct from transient errors.

**Source.** `LibrarySource` mirrors `TodoistSource`: `name = "library"`,
interval 360 minutes, `max_age_minutes` 1440 (Claude's calls; data changes
slowly and the site should not be polled often). After a `LibraryAuthError` the
source stops fetching until the process restarts, so a wrong PIN is tried once
per start, not every interval, and the error is recorded in `last_error`.

**Query.** `get_library(repo, settings, clock)` returns loans sorted by due
date, each with `overdue`; `next_due`; `overdue_count`; `ready_count`;
`reservations_total`; `as_of`; `stale`. "Overdue" compares the due date to
today in a configured timezone (new setting, default `Europe/Copenhagen`;
the repo has none today).

**API and MCP.** `GET /library` (404 until first data, like `/tasks`) and MCP
`get_library`, read-only, same shape.

**Config.** `HOMESERVER_LIBRARY_CARD` (CPR) and `HOMESERVER_LIBRARY_PIN` as
`SecretStr`, empty-string-as-unset like the existing secrets; interval and
max-age settings; `.env.example` and README entries. Source registered only
when both secrets are set.

**Testing.** TDD. Unit tests on the query with fake snapshots (overdue today /
yesterday, nothing borrowed, only waiting reservations, stale). Source tests with
the fake client, including auth-error-stops-retrying. A test that a failing
login's stored `last_error` and logs contain neither CPR nor PIN. The real
client gets recorded-fixture tests once it exists.

## Left to the builder

Module layout and names, payload field details beyond the sketch, the
mechanism for "stop after auth error", exact HTTP/JSON handling of the real
client, and the PR split (suggested: PR 1 hub side with fake client; PR 2 real
client, written after the spike; HA tile in the HA plan).
