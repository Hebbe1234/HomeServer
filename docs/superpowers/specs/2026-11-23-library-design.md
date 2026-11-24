# Library loans and reservations: design

Status: approved; spike done 2026-11-23 (the website route is feasible, see "Spike result"); source, website client, query, `GET /library` and MCP `get_library` implemented 2026-11-24; titles resolved 2026-11-24. Date: 2026-11-23. Issue: #125.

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

- The card number (or CPR) or PIN appearing anywhere but the server's `.env`: not in the
  database, logs, `last_error` (which `source_status` and MCP expose), URLs,
  exception text, or test fixtures.
- Locking the owner's library card by retrying a wrong PIN.
- Hammering the library's site.
- Old loans shown as current with no stale flag.

## Constraints

- No documented public patron API was found. The Danish public libraries'
  Adgangsplatformen needs a client ID registered through DBC with the
  libraries' approval, which the owner does not expect to get.
- The owner logs in with a card number (or CPR) and PIN, so scripting the website login is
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
- **B. Script the website login (card number or CPR + PIN) (chosen by the owner).** Works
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

**Spike result (done 2026-11-23, script was throwaway and is not committed).**
The scripted login works with no captcha and no MitID step. Facts the client is
built on:

- `GET https://www.aalborgbibliotekerne.dk/login` redirects (302) to
  `https://login.bib.dk/oauth/authorize?...&agency=785100` and on to
  `https://login.bib.dk/login`, a plain HTML page with a form
  `id="borchk-login-form"`: text input `loginBibDkUserId`, password input
  `pincode`, hidden `agency` and `libraryName`. The form's `action` is
  per-session (`/login/identityProviderCallback/borchk/<hash>`) and must be read
  from the page, not hard-coded. A single `POST` (urlencoded) with the id and
  PIN redirects back through
  `https://www.aalborgbibliotekerne.dk/openid-connect/adgangsplatformen` and
  leaves a session cookie. Success is detected by the final host being the
  library site; staying on `login.bib.dk` means the login failed.
- **The library card number (laanernummer) works as `loginBibDkUserId`, so the
  CPR does not need to be stored.** `HOMESERVER_LIBRARY_CARD` takes the card
  number (a CPR also works); the docs recommend the card number.
- With the session cookie, `GET /dpl-react/user-tokens` returns JavaScript, not
  JSON: `window.dplReact.setToken("library", "<token>")` and
  `window.dplReact.setToken("user", "<token>")`. The `user` token is the bearer
  token for the data API.
- Data API base URL is read from the pages' `data-fbs-base-url` attribute
  (`https://fbs-openplatform.dbc.dk`); agency id `785100`. With
  `Authorization: Bearer <user token>`:
  - loans: `GET /external/785100/patrons/patronid/loans/v2` (no `v1` in this
    path: `/external/v1/...` is 404 for loans);
  - reservations: `GET /external/v1/785100/patrons/patronid/reservations/v2`.
- Loan item: `loanDetails.dueDate` (`YYYY-MM-DD`), `loanDetails.loanId` (int),
  `loanDetails.recordId`, `loanDetails.loanDate`, `isRenewable`,
  `renewalStatusList`, `loanDetails.expectedOverdueFee`. Reservation item:
  `reservationId` (int), `recordId`, `state` (string), `pickupDeadline` (null
  unless ready), `expiryDate`, `dateOfReservation`, `numberInQueue`,
  `pickupBranch`.
- **Responses carry no titles**, only `recordId` (the FBS record id, equal to the catalogue "faust" number).
  Title lookup (spike 2026-11-24, from the site's public bundle and one live call): `biblio-adapter.dbc.dk`
  is only for digital loans; physical titles come from the FBI GraphQL API
  `POST https://fbi-api.dbc.dk/fbcms-vis/graphql` (`data-fbi-global-base-url`) with
  `Authorization: Bearer <library token>` (the public token from `user-tokens`; it also works without a login),
  body `{"query": "query($faust: String!) { manifestation(faust: $faust) { titles { full } } }",
  "variables": {"faust": "<recordId>"}}`. Answer: `data.manifestation.titles.full[0]`; `manifestation` is
  null for an unknown id. The client does at most 50 sequential lookups per fetch, one per distinct id, and
  falls back to the `recordId` on any failure.
- The `state` value for a reservation that is ready to pick up has not been
  observed yet (the owner had one non-ready reservation). Until it is known the
  client must map unknown states to `"waiting"` and log nothing sensitive; a
  `pickupDeadline` that is not null is a strong sign of "ready".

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

**Config.** `HOMESERVER_LIBRARY_CARD` (library card number, or CPR) and `HOMESERVER_LIBRARY_PIN` as
`SecretStr`, empty-string-as-unset like the existing secrets; interval and
max-age settings; `.env.example` and README entries. Source registered only
when both secrets are set.

**Testing.** TDD. Unit tests on the query with fake snapshots (overdue today /
yesterday, nothing borrowed, only waiting reservations, stale). Source tests with
the fake client, including auth-error-stops-retrying. A test that a failing
login's stored `last_error` and logs contain neither card/CPR nor PIN. The real
client is tested against recorded, anonymised fixtures (login page, token
script, loans and reservations JSON) served by a fake HTTP transport; it is never
tested against the live site in CI.

## Left to the builder

Module layout and names, payload field details beyond the sketch, the
mechanism for "stop after auth error", exact HTTP/JSON handling of the real
client, and the PR split (suggested: PR 1 hub side with fake client; PR 2 real
client, written after the spike; HA tile in the HA plan).
