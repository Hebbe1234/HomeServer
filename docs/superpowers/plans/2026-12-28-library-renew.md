# Renew library loans Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use `- [ ]`.

**Goal:** A Renew button on the Library page that renews one loan.

**Architecture:** `WebsiteLibraryClient.renew` -> `LibrarySource.renew` (lock, auth latch,
scrubbing, snapshot) -> `POST /library/loans/{loan_id}/renew` -> button in `LibraryPage.tsx`.

**Spec:** `docs/superpowers/specs/2026-12-28-library-renew-design.md`

## Global Constraints

- One login and one renewal request per click; never retried.
- Card and PIN never in logs, exceptions or responses.
- Guest mode: 403. Fixtures and fakes only; never call the live site.

## Review Focus

- Double tap or a scheduled fetch at the same time: serialized by one lock.
- Renewal POST succeeds but the re-read fails: still reported renewed, stored due updated.
- "renewed" but the due date did not move: the page says so.
- Renewal POST times out: "could not confirm", not "failed".
- Loan already returned (id not in the snapshot): 404 without logging in.

### Task 1: client and source

**Files:** `src/homeserver/sources/library/{client,website_client,source}.py`;
tests `tests/unit/test_library_{website_client,source}.py`

**Produces:** `RenewOutcome(statuses: list[str], due: date | None, snapshot: LibrarySnapshot | None)`;
`LibraryClient.renew(loan_id: str) -> RenewOutcome`;
`LibrarySource.renew(loan_id: str) -> tuple[RenewOutcome, list[Record]]` (records empty when snapshot is None).

- [ ] Failing tests: POST body is `[1001]` to `.../loans/renew/v2`, exactly one; statuses and new due
  parsed; re-read failure gives `snapshot is None`; rejected login latches the source; errors scrubbed.
- [ ] Implement: factor login/tokens/base and the snapshot read out of `fetch`; `fetch` and `renew`
  in the source share an `asyncio.Lock`.
- [ ] `uv run pytest tests/unit/test_library_*.py`, commit.

### Task 2: API

**Files:** `src/homeserver/api/library.py`; test `tests/unit/test_library_api.py` (or integration, matching the existing file); README.

**Produces:** `POST /library/loans/{loan_id}/renew` ->
`{"renewed": bool, "reasons": [str], "due": date | null, "previous_due": date}`.
403 guest; 503 not configured; 404 unknown loan; 502 library failure (fixed text, no exception detail).

- [ ] Failing tests for each status code and the stored snapshot's new due date.
- [ ] Implement; find the source in `request.app.state.registry`; store records and `mark_success`,
  or patch the latest snapshot's `due` when there are none.
- [ ] Run tests, `ruff`, `mypy`, commit.

### Task 3: web

**Files:** `web/src/api/library.ts`, `web/src/pages/LibraryPage.tsx`, `web/src/styles.css`; tests beside them.

**Produces:** `renewLoan(id: string): Promise<RenewResult>`.

- [ ] Failing tests: button only when `renewable === true` and guest is off; disabled while
  running; success shows "Renewed, now due <date>" and reloads; refusal shows the reason; unchanged
  date shows "The due date did not change"; error shows "Could not confirm the renewal. Check the due date before trying again."
- [ ] Implement, run `vitest`, `tsc`, `eslint`, commit.
