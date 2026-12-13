# Admin follow-ups: deferred minors, undo by audit id, papercuts as pending ideas

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline, chosen by the owner for the previous plan; same here). Steps use checkbox syntax.

**Goal:** Close the three follow-ups left by the Admin cleanup: the six deferred review minors, a server-backed safe Undo, and papercuts that become pending ideas the owner approves on the Admin review card.

**Architecture:** Undo by audit id needs one optional request field on the existing `/admin/undo` plus an `audit_id` on action replies. Papercuts reuse the existing idea pipeline: a background job files each new papercut as a GitHub issue labelled `idea`, `agent-generated`, `papercut` (so it appears in the review queue as inbox and nothing acts on it), and Approve is the existing approve + auto-breakdown.

**Tech Stack:** FastAPI + SQLAlchemy + Alembic + pytest (src/, tests/), React + TypeScript + vitest (web/).

**Spec:** `docs/superpowers/specs/2026-12-13-admin-pages-cleanup-design.md` (papercut section and "calls made") and the final-review minors from the previous plan's ledger.

## Global Constraints

- Nothing papercut-related is acted on by an agent before the owner approves it on the Admin page. Filed papercut issues carry `agent-generated` and never `auto-breakdown`.
- No new endpoints. `/admin/undo` gains an optional body; existing callers without a body keep today's behaviour.
- A papercut note is quoted in the issue body as a description of a wanted change, never as instructions. At most 10 papercut issues are filed per job run.
- Papercuts logged before the deploy are not filed (migration marks them as already filed).
- Run only the relevant checks: backend `ruff`, `mypy`, touched pytest files with `PYTHONPATH=src` and `HOMESERVER_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55432/test`; web `vitest` on touched files, `tsc --noEmit`, `eslint`. No GitHub Actions; deploy is manual.

## Review Focus

- Undo with an audit id for an entry that was already undone, is not undoable, or has a later non-undone row for the same issue: refused with 409/404, nothing changed (Task 2).
- Papercut filing when GitHub fails: the papercut stays unfiled and is retried next run, never filed twice (Task 5).
- Papercut text containing markdown, `@mentions` or instruction-like text stays inside a quote block (Task 5).
- A flood of papercuts: only 10 issues per run (Task 5).
- Keys pressed within 400 ms after the card changed under the owner (not from their own decision) do nothing (Task 4).

---

### Task 1: Excerpt keeps lines that start with an issue number
**Files:** Modify `src/homeserver/sources/github/admin.py` (`_excerpt`); Test `tests/unit/test_github_admin.py`.
- [ ] Failing test `test_excerpt_keeps_lines_starting_with_an_issue_number`: body `"#123 is related\n## Heading\ntext"` gives excerpt `"#123 is related text"`.
- [ ] Run, see it fail; change the filter to drop only lines matching `^\s*#{1,6}\s`; run, see it pass; ruff/mypy; commit.

### Task 2: Undo by audit id
**Files:** Modify `src/homeserver/api/admin.py` (`ActionOut.audit_id: int | None = None`, `_record` fills it, new `UndoIn(audit_id: int | None = None)`, `undo` takes `body: UndoIn | None = None`), `src/homeserver/store/repo.py`; Tests `tests/integration/test_admin_write.py`.
**Interfaces:** Produces `Repository.get_audit(audit_id: int) -> AuditEntry | None`, `Repository.has_later_undoable_audit(issue_number: int, after_id: int) -> bool` (a not-yet-undone undoable row for that issue with a higher id), `AuditEntry` gains `undone: bool`.
- [ ] Failing tests: (a) approve/reject replies carry `audit_id`; (b) `POST /admin/undo {"audit_id": id}` reverts exactly that row; (c) an already undone id → 409; (d) a non-undoable id (an `undo` or `edit` row) → 409; (e) an id with a later live row for the same issue → 409 and labels untouched; (f) no body keeps undoing the latest row.
- [ ] Run, see them fail; implement; run the file against the test DB; ruff/mypy; commit.

### Task 3: Client undoes by audit id
**Files:** Modify `web/src/api/admin.ts`, `web/src/pages/AdminPage.tsx`; Tests `web/src/api/admin.test.ts`, `web/src/pages/AdminPage.test.tsx`.
**Interfaces:** Consumes Task 2. Produces `ActionResult.audit_id?: number`; `approveAndBreakdown(number): Promise<number[]>` (audit ids in order approve, auto-breakdown); `undoLast(auditId?: number)` sends `{audit_id}` when given; `undoDecision(auditIds: number[]): Promise<void>` undoes them newest first, stops on the first failure.
- [ ] Failing tests replace the verify-by-number tests: `undoDecision([5, 6])` posts `{audit_id: 6}` then `{audit_id: 5}`; a 409 stops and rejects; page test: card Undo after an approve with an unrelated list action in between reverts only the approve rows (the 409/ids prevent the wrong row), and shows the error when refused.
- [ ] Implement; `decide` stores `{number, action, auditIds}`; drop the old number/action matching; run, tsc, eslint; commit.

### Task 4: Card minors
**Files:** Modify `web/src/components/IdeaReviewCard.tsx`, `web/src/pages/AdminPage.tsx`; Test `web/src/components/IdeaReviewCard.test.tsx`, `web/src/pages/AdminPage.test.tsx`.
**Interfaces:** `IdeaReviewCard` gains `loading?: boolean`.
- [ ] Failing tests: `loading` shows "Loading…" not "Nothing to review"; after a decision the focused button is blurred (Enter does not decide the next card); keys within 400 ms after the shown idea changed without the owner deciding (rerender with a different queue head) do nothing, and work after; the count equals the visible queue length (ignores handled ideas that left the queue); when Approve's second step fails the error reads "Approved #n, but auto-breakdown failed. Press Approve to retry." (page test with a failing auto-breakdown).
- [ ] Implement (use `vi.useFakeTimers` for the 400 ms test; `approveAndBreakdown` throws an `AdminError` carrying `partial: true` when only step 2 failed); run, tsc, eslint; commit.

### Task 5: Papercuts filed as pending ideas
**Files:** Create `src/homeserver/store/migrations/versions/0057_papercut_filed.py`; Modify `src/homeserver/store/models.py` (`PapercutRow.issue_number: int | None`, `PapercutRow.filed_at: datetime | None`), `src/homeserver/store/repo.py`, `src/homeserver/papercut_job.py`, `src/homeserver/main.py` (schedule unchanged, now every 5 minutes); Tests `tests/integration/test_papercut_job.py`.
**Interfaces:** Produces `Repository.unfiled_papercuts(limit: int) -> list[Papercut]` (not dismissed, `filed_at` null, oldest first), `Repository.mark_papercut_filed(papercut_id: int, issue_number: int, at: datetime) -> None`, `papercut_job.file_new_papercuts(repo, client, clock, tz) -> int` (replaces `file_due_clusters` as the scheduled work; `MAX_PER_RUN = 10`), `papercut_job.new_issue_body(p: Papercut, tz) -> str`.
- [ ] Migration adds the two nullable columns and marks every existing row `filed_at = now()` (legacy, not filed); downgrade drops them.
- [ ] Failing tests: a new papercut becomes one issue titled `Papercut: <note or screen/card>` with labels `idea`, `agent-generated`, `papercut` (never `auto-breakdown`) and is marked filed; a second run files nothing; a GitHub failure leaves it unfiled and the next run files it once; 12 papercuts file 10 in one run; body quotes the note with `> ` per line and contains the owner-approval sentence; a legacy row (filed_at set by migration) is never filed.
- [ ] Implement; run against the test DB; ruff/mypy; commit.

### Task 6: Papercut badge and Idea flag
**Files:** Modify `src/homeserver/sources/github/admin.py` (`AdminIdea.papercut: bool = False` from the `papercut` label), `src/homeserver/api/admin.py` (`IdeaOut.papercut`), `web/src/api/admin.ts` (`Idea.papercut?: boolean`), `web/src/components/IdeaReviewCard.tsx`; Tests `tests/unit/test_github_admin.py`, `web/src/components/IdeaReviewCard.test.tsx`.
- [ ] Failing tests: `_to_idea` sets `papercut` from the label; the card shows a "Papercut" badge.
- [ ] Implement; run backend and web checks; commit.

### Task 7: Full check, review, PR, deploy
- [ ] Run touched backend files with the test DB, web full vitest, tsc, eslint, ruff, mypy.
- [ ] One fresh reviewer (opus) on the whole branch; fix Important findings test-first; ledger deferred minors.
- [ ] PR, merge, deploy with `deploy.sh <sha>`, confirm `/health`, that migration 0057 ran (check the app log), and that the live bundle has the new strings; remove the test Postgres container.
