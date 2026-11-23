# Library Source (hub side) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store the owner's library loans and reservations as a source and expose them through `GET /library` and MCP `get_library`, behind a `LibraryClient` interface served by a fake client.

**Architecture:** A `library` source mirrors `TodoistSource` (one snapshot `Record` per fetch). A `LibraryClient` protocol hides where data comes from; this plan ships only `FakeLibraryClient`. The website-login client is a later plan, written after the feasibility spike. Until it exists the source is never registered, so the feature is inert in production.

**Tech Stack:** Python 3.12, FastAPI, pydantic-settings, SQLAlchemy (existing repo), MCP SDK, pytest, ruff, strict mypy, `uv`.

**Spec:** `docs/superpowers/specs/2026-11-23-library-design.md` (issue #125)

## Global Constraints

- Source name `library`, record kind `library_snapshot`, interval default 360 minutes, max age default 1440 minutes.
- Secrets are `SecretStr`, env prefix `HOMESERVER_`, blank string means unset: `HOMESERVER_LIBRARY_CARD`, `HOMESERVER_LIBRARY_PIN`.
- New setting `HOMESERVER_TIMEZONE`, default `Europe/Copenhagen`, must be a valid IANA zone.
- The CPR and PIN must never appear in the database, logs, `last_error`, URLs, exception text or test fixtures (use obviously fake values such as `0000000000` / `0000`).
- Read-only: no renew, cancel or reserve.
- After a `LibraryAuthError` the source never calls the client again until the process restarts.
- Quality gates for every task: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest tests/unit`. Integration tests need `HOMESERVER_TEST_DATABASE_URL` (see the project memory for the local `pgserver` setup; CI provides Postgres).
- Workflow: one branch + PR per task, PR body `Refs #125`, squash merge after CI is green. Commits end with the Co-Authored-By line; PR bodies end with the Claude Code line.

## Review Focus

1. A loan due today is not overdue and is the `next_due` (compared in the configured timezone, not UTC: at 00:30 Copenhagen time UTC is still the previous day).
2. An empty snapshot (nothing borrowed, nothing reserved) returns 200 with zero counts and `next_due` null, not 404; 404 is only for "never fetched".
3. A failed login with the fake client raising a message that contains the CPR and PIN stores a `last_error` containing neither, and the source stops calling the client afterwards.
4. After a failed fetch the previous snapshot is still served, with `stale` true once older than max age.
5. A reservation whose state is not `ready` counts toward `reservations_total` but not `ready_count`.

---

### Task 1: Settings

**Files:**
- Modify: `src/homeserver/core/config.py`
- Modify: `.env.example`, `compose.yaml` (pass the new variables like `HOMESERVER_TODOIST_TOKEN`)
- Test: `tests/unit/test_config.py`

**Interfaces:**
- Produces: `Settings.library_card: SecretStr | None`, `Settings.library_pin: SecretStr | None`, `Settings.library_interval_minutes: int = 360`, `Settings.library_max_age_minutes: int = 1440`, `Settings.timezone: str = "Europe/Copenhagen"`.

- [ ] **Step 1: Write failing tests** in `tests/unit/test_config.py`: `test_library_secrets_blank_is_unset` (empty `HOMESERVER_LIBRARY_CARD`/`PIN` give `None`); `test_library_defaults` (360, 1440, `"Europe/Copenhagen"`); `test_library_interval_must_be_positive` (0 raises `ValidationError`, same style as the weather cases); `test_timezone_must_be_valid` (`"Mars/Base"` raises `ValidationError`); `test_library_secrets_not_in_repr` (`"0000000000"` and `"0000"` absent from `repr(settings)`).
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_config.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the fields above; add both secrets to the existing `_blank_is_unset` validator list; add a `field_validator("timezone")` that raises `ValueError` unless `zoneinfo.ZoneInfo(value)` succeeds.
- [ ] **Step 4: Update** `.env.example` (commented `HOMESERVER_LIBRARY_CARD=`, `_PIN=`, `_INTERVAL_MINUTES=360`, `_MAX_AGE_MINUTES=1440`, `HOMESERVER_TIMEZONE=Europe/Copenhagen`, with a note that card is the CPR number) and `compose.yaml` (`${VAR:-}` for card and pin only).
- [ ] **Step 5: Run** the gates. Expected: all PASS.
- [ ] **Step 6: Commit** `feat(config): library and timezone settings`.

### Task 2: Client interface, snapshot types, fake client

**Files:**
- Create: `src/homeserver/sources/library/__init__.py` (empty), `src/homeserver/sources/library/client.py`
- Test: `tests/unit/test_library_client.py`

**Interfaces:**
- Produces, all in `client.py`:
  - `@dataclass(frozen=True) class Loan: id: str; title: str; due: date`
  - `@dataclass(frozen=True) class Reservation: id: str; title: str; state: str; pickup_by: date | None` (`state` is `"ready"` or `"waiting"`)
  - `@dataclass(frozen=True) class LibrarySnapshot: loans: list[Loan]; reservations: list[Reservation]`
  - `class LibraryAuthError(Exception)`
  - `class LibraryClient(Protocol): async def fetch(self) -> LibrarySnapshot`
  - `class FakeLibraryClient(snapshot: LibrarySnapshot | None = None, error: Exception | None = None)` with a `calls: int` counter; `fetch` increments it, raises `error` if set, else returns `snapshot` (an empty snapshot if `None`).

- [ ] **Step 1: Write failing tests**: `test_fake_returns_snapshot_and_counts_calls`, `test_fake_raises_configured_error`, `test_fake_default_is_empty_snapshot`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_library_client.py -v`. Expected: FAIL (import error).
- [ ] **Step 3: Implement** the types in `client.py`.
- [ ] **Step 4: Run** the gates. Expected: PASS.
- [ ] **Step 5: Commit** `feat(library): client interface and fake client`.

### Task 3: LibrarySource and registration

**Files:**
- Create: `src/homeserver/sources/library/source.py`
- Modify: `src/homeserver/sources/library/__init__.py` (add `build_library_client`), `src/homeserver/main.py` (`default_registry`)
- Test: `tests/unit/test_library_source.py`

**Interfaces:**
- Consumes: Task 1 settings; Task 2 `LibraryClient`, `LibraryAuthError`, `LibrarySnapshot`.
- Produces:
  - `SNAPSHOT_KIND = "library_snapshot"`
  - `class LibrarySource(client: LibraryClient, secrets: Sequence[str], interval_minutes: int, max_age_minutes: int, now: Callable[[], datetime] = ...)` with `name = "library"` and `async def fetch(self) -> list[Record]`. One record: `external_id` = `observed_at.isoformat()`, payload `{"loans": [{"id","title","due": "YYYY-MM-DD"}], "reservations": [{"id","title","state","pickup_by": "YYYY-MM-DD" | None}]}`.
  - `build_library_client(settings: Settings) -> LibraryClient | None` in `sources/library/__init__.py`; returns `None` for now (the website client plan replaces the body).
- Behaviour of `fetch`: any exception from the client is replaced by a new exception of the same kind (`LibraryAuthError` stays `LibraryAuthError`, anything else becomes `RuntimeError`) whose message has every non-empty string in `secrets` replaced by `***`, raised `from None` so the original traceback (which may hold credentials) is not logged. After a `LibraryAuthError` a flag is set and every later `fetch` raises `LibraryAuthError("library login failed earlier; restart the hub to retry")` without calling the client.
- `default_registry` registers `LibrarySource` only when `build_library_client(settings)` is not `None` and both card and PIN are set, passing `[card, pin]` secrets.

- [ ] **Step 1: Write failing tests** (use `FakeLibraryClient`, `now=lambda: NOW`): `test_fetch_returns_one_snapshot_record` (payload shape exactly as above, dates as ISO strings, `observed_at == NOW`); `test_empty_snapshot_still_records`; `test_error_message_is_scrubbed` (client raises `RuntimeError("bad 0000000000 pin 0000")`, `pytest.raises(RuntimeError)` message equals `"bad *** pin ***"`, `__cause__` is `None` and `__suppress_context__` is true); `test_auth_error_stops_retrying` (second `fetch` raises `LibraryAuthError`, `client.calls == 1`); `test_auth_error_message_scrubbed`; `test_registry_skips_library_without_client` (settings with card and pin set, `default_registry` has no `library` source, mirroring the Todoist registry tests in `tests/unit/test_todoist_source.py`).
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_library_source.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `LibrarySource`, `build_library_client` and the `default_registry` branch.
- [ ] **Step 4: Run** the gates. Expected: PASS.
- [ ] **Step 5: Commit** `feat(library): library source with credential scrubbing and auth-error stop`.

### Task 4: Query layer

**Files:**
- Modify: `src/homeserver/queries.py`
- Test: `tests/unit/test_library_query.py` (use the in-memory/fake repository style of the existing `tests/unit/test_queries.py`)

**Interfaces:**
- Consumes: stored records from Task 3; `Settings.timezone`, `Settings.library_max_age_minutes`.
- Produces in `queries.py`:
  - `@dataclass(frozen=True) class LoanResult: id: str; title: str; due: date; overdue: bool`
  - `@dataclass(frozen=True) class ReservationResult: id: str; title: str; state: str; pickup_by: date | None`
  - `@dataclass(frozen=True) class LibraryResult: loans: list[LoanResult]; reservations: list[ReservationResult]; next_due: date | None; overdue_count: int; ready_count: int; reservations_total: int; as_of: datetime; stale: bool`
  - `def get_library(repo: Repository, settings: Settings, clock: Clock) -> LibraryResult | None` using `repo.latest_record("library", "library_snapshot")`; `None` if there is no record.
- Rules: loans sorted by `(due, title, id)`; `overdue` is `due < today` where today is `clock.now().astimezone(ZoneInfo(settings.timezone)).date()`; `next_due` is the earliest `due` over all loans or `None`; `ready_count` counts reservations with `state == "ready"`; `reservations_total` is all reservations; `stale` as in `get_tasks` using `library_max_age_minutes`.

- [ ] **Step 1: Write failing tests**: `test_none_when_never_fetched`; `test_due_today_is_not_overdue`; `test_due_yesterday_is_overdue_and_counted`; `test_overdue_uses_local_date_not_utc` (clock `2026-11-22T23:30Z` = 00:30 on the 23rd in Copenhagen; a loan due the 22nd is overdue, one due the 23rd is not); `test_loans_sorted_by_due_then_title`; `test_next_due_none_without_loans`; `test_ready_vs_total_reservations` (two ready, one waiting gives 2 and 3; a state `"in_transit"` counts only toward total); `test_empty_snapshot_returns_zero_counts`; `test_stale_after_max_age_but_data_kept`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_library_query.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the dataclasses and `get_library` (parse ISO date strings with `date.fromisoformat`).
- [ ] **Step 4: Run** the gates. Expected: PASS.
- [ ] **Step 5: Commit** `feat(library): get_library query`.

### Task 5: REST and MCP

**Files:**
- Create: `src/homeserver/api/library.py`
- Modify: `src/homeserver/main.py` (include router), `src/homeserver/mcp/server.py` (tool)
- Test: `tests/integration/test_library_api.py` (copy the fixtures style of `tests/integration/test_tasks_api.py`), `tests/integration/test_mcp.py` (new case beside the `list_tasks` one)

**Interfaces:**
- Consumes: `get_library`, `LibraryResult` from Task 4.
- Produces in `api/library.py`: pydantic `LoanOut(id, title, due: date, overdue: bool)`, `ReservationOut(id, title, state, pickup_by: date | None)`, `LibraryStatus(loans, reservations, next_due: date | None, overdue_count: int, ready_count: int, reservations_total: int, as_of: datetime, stale: bool)`, router with `GET /library` (404 `"no library data yet"` when `get_library` returns `None`); MCP tool `get_library()` (read-only) returning `LibraryStatus(...).model_dump(mode="json")`, or `{"available": False, "reason": "no library data yet"}`.

- [ ] **Step 1: Write failing tests**: REST `test_404_before_first_fetch`, `test_returns_snapshot_with_counts_and_flags`, `test_empty_snapshot_is_200_with_zeros`, `test_stale_flag_after_max_age`; MCP `test_get_library_returns_status` and `test_get_library_unavailable`.
- [ ] **Step 2: Run** `uv run pytest tests/integration/test_library_api.py tests/integration/test_mcp.py -v`. Expected: new tests FAIL.
- [ ] **Step 3: Implement** the router, include it in `create_app`, add the MCP tool with a one-line docstring like `list_tasks`.
- [ ] **Step 4: Run** the gates plus the integration tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(library): GET /library and MCP get_library`.

### Task 6: Docs

**Files:**
- Modify: `README.md` (a "Library" section next to the Todoist one), `docs/superpowers/specs/2026-11-23-library-design.md` (status line)

- [ ] **Step 1: Write** the README section: what the source shows, the two secrets and that the card is the CPR number stored only in `.env`, that it is inert until the website client lands, and `GET /library` / `get_library` shapes.
- [ ] **Step 2: Run** the gates. Expected: PASS.
- [ ] **Step 3: Commit** `docs(library): README section`.

---

## Self-review notes

Spec coverage: source, data shape, client interface and fake, settings and secrets, stop-after-auth-error, scrubbing, query with overdue/timezone, REST, MCP, docs are each in a task. The spike, the website client, the HA tile and reminders are deliberately outside this plan (spec non-goals or a later plan). Types: `Loan`/`Reservation`/`LibrarySnapshot` (Task 2) feed the payload in Task 3, which Task 4 reads; `LibraryResult` (Task 4) is what Task 5 serialises.
