# Admin, Inbox, Dev and Backlog Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Admin open on a one-at-a-time ideas review card with everything else folded, give Inbox, Backlog and Dev the same calm look, and stop rejected ideas from reappearing.

**Architecture:** Front end only apart from three read-only fields on the ideas list. A small pure "decided set" guards every server list against stale data. A shared `Fold` component (native `<details>`) and an `IdeaReviewCard` (modelled on `TriageCard`) carry the new look; existing panels stay mounted and keep fetching their own data.

**Tech Stack:** React + TypeScript + vitest (web/), FastAPI + pytest (src/, tests/).

**Spec:** `docs/superpowers/specs/2026-12-13-admin-pages-cleanup-design.md`. Papercut changes are a separate follow-up plan.

## Global Constraints

- Approve always means `approve` then `auto-breakdown` with `enabled=true` forced; there is no approve-only.
- No new action endpoints. Backend change limited to read-only fields on `GET /admin/ideas`.
- Existing behaviour of bulk actions, undo, edit, children, taste ledger and the admin token flow is unchanged; only placement, folding and styling change.
- Reject on key `R` is instant, no comment prompt; Undo reopens the issue.
- A folded panel must stay mounted so its status and "needs attention" mark are visible while closed.
- Checks to run per task: `cd web && npx vitest run <touched files>`, `npx tsc --noEmit`, `npx eslint <touched files>`; backend tasks: `ruff`, `mypy`, the touched pytest files. No GitHub Actions; deploy is manual.

## Review Focus

- Rejecting five ideas in a row with slow or stale list responses: none reappear (Task 1).
- A failed decision (server error) puts the card back and does not leave it hidden (Task 1, Task 3).
- Approve where the second call fails: card stays, error shown, no half-hidden idea (Task 3).
- Empty queue, one idea left, and a queue that shrinks while a card is shown (Task 3).
- An idea that already carries `auto-breakdown` is not toggled off by Approve (Task 2).
- Keyboard keys do nothing while typing in an input or textarea (Task 3).

---

### Task 1: Decided-set guard (fixes the reappearing ideas)

**Files:**
- Modify: `web/src/adminState.ts`, `web/src/pages/AdminPage.tsx` (the `run` fetch and `act`/`undo`)
- Test: `web/src/adminState.test.ts`, `web/src/pages/AdminPage.test.tsx`

**Interfaces:**
- Produces: `type Decided = ReadonlyMap<number, number>` (issue number to decided-at ms); `markDecided(d: Decided, numbers: number[], now: number): Decided`; `unmarkDecided(d: Decided, numbers: number[]): Decided`; `dropDecided(list: Idea[], d: Decided, now: number): Idea[]` (hides ideas decided within `DECIDED_TTL_MS = 120_000`); `pruneDecided(d: Decided, list: Idea[], now: number): Decided` (forgets entries absent from `list` or older than the TTL).

- [ ] **Step 1: Write failing unit tests** in `adminState.test.ts`: `dropDecided` hides a decided idea inside the TTL and shows it after; `pruneDecided` drops numbers missing from the server list; `unmarkDecided` makes it visible again.
- [ ] **Step 2: Write the failing page test** `rejecting five in a row never brings them back`: fake timers, mock `fetchIdeas` to keep returning all five as open for 90 s after the last `runAction`, press Reject five times, advance 60 s so the poll fires, assert none of the five titles is in the document, then let the mock return the list without them and assert they stay absent.
- [ ] **Step 3: Run to confirm both fail**: `cd web && npx vitest run src/adminState.test.ts src/pages/AdminPage.test.tsx`.
- [ ] **Step 4: Implement** the four pure functions in `adminState.ts`; in `AdminPage.tsx` keep a `useRef<Decided>`; call `markDecided` in `act`, `unmarkDecided` in `failed`/`restore`; in the fetch `then`, set `setIdeas(dropDecided(list, ref.current, Date.now()))` and update the ref with `pruneDecided`. On Undo, `unmarkDecided` for that number.
- [ ] **Step 5: Run the touched tests, tsc, eslint** and confirm green.
- [ ] **Step 6: Commit** `fix: stale idea lists no longer resurrect decided ideas`.

### Task 2: Approve with breakdown (two calls, one decision)

**Files:**
- Modify: `web/src/api/admin.ts`
- Test: `web/src/api/admin.test.ts` (create if absent, following `taste.test.ts`)

**Interfaces:**
- Produces: `approveAndBreakdown(number: number): Promise<void>` (POST approve, then POST auto-breakdown with `enabled: true`; rejects with the first failure); `undoDecision(action: IdeaAction): Promise<void>` (calls `undoLast` twice for `approve`, once otherwise).

- [ ] **Step 1: Failing tests**: `approveAndBreakdown` sends approve then auto-breakdown with `{enabled: true}` in that order; if approve fails the second call is not made; if the second fails the promise rejects; `undoDecision("approve")` calls `undoLast` twice.
- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Implement** both functions in `api/admin.ts` using the existing `runAction` and `undoLast`.
- [ ] **Step 4: Run tests, tsc, eslint.**
- [ ] **Step 5: Commit** `feat: approve always sets auto-breakdown`.

### Task 3: Review card

**Files:**
- Create: `web/src/components/IdeaReviewCard.tsx`, `web/src/components/IdeaReviewCard.test.tsx`
- Modify: `web/src/pages/AdminPage.tsx` (render the card first), `web/src/api/admin.ts` (extend `Idea` with `created_at: string | null`, `excerpt: string`, `theme: string | null`)

**Interfaces:**
- Consumes: `approveAndBreakdown`, `undoDecision`, `runAction`, Task 1's decided guard through an `onDecide(numbers, action)` prop owned by `AdminPage`.
- Produces: `IdeaReviewCard({ queue: Idea[]; onDecide: (n: number, action: "approve" | "park" | "reject") => Promise<void>; onUndo: () => void })`. `queue` is ideas with `status === "inbox"`, oldest first (sorted by `AdminPage` before passing).

- [ ] **Step 1: Failing tests** in `IdeaReviewCard.test.tsx`: shows title, excerpt, theme, age and "1 of N"; keys `a`, `p`, `r` decide the current idea and advance; keys are ignored when focus is in an input; Approve button label is "Approve + breakdown"; empty queue shows "Nothing to review"; a rejected `onDecide` keeps the same card and shows an error; after a reject a toast "Rejected #n. Undo" appears and Undo calls `onUndo`.
- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Implement** the component following `TriageCard.tsx` for key handling and focus; the card advances optimistically and re-shows on rejection.
- [ ] **Step 4: Wire into `AdminPage`** above all other content: build the queue, `onDecide` calls the existing `act` path so Task 1's guard applies; epics and needs-human ideas get a small badge.
- [ ] **Step 5: Run the touched tests, tsc, eslint; commit** `feat: one-at-a-time ideas review card`.

### Task 4: Ideas list read-only fields (backend)

**Files:**
- Modify: `src/homeserver/sources/github/admin.py` (`AdminIdea`, `_to_idea`), `src/homeserver/api/admin.py` (`IdeaOut`, `_idea_out`)
- Test: `tests/unit/test_github_admin.py`, `tests/integration/test_admin_api.py`

**Interfaces:**
- Produces: `AdminIdea.created_at: datetime | None`, `AdminIdea.excerpt: str` (first 200 characters of the issue body, markdown headings stripped), `AdminIdea.theme: str | None` (the issue's `theme:*` label, else `None`); `IdeaOut` exposes `created_at: str | None`, `excerpt: str`, `theme: str | None`.

- [ ] **Step 1: Failing tests**: `_to_idea` fills the three fields from a raw GitHub issue; an issue with no body gives `excerpt == ""`; `GET /admin/ideas` includes them.
- [ ] **Step 2: Run, confirm fail.** (`pytest tests/unit/test_github_admin.py tests/integration/test_admin_api.py -q`)
- [ ] **Step 3: Implement**; no new GitHub requests (all fields come from the list response already fetched).
- [ ] **Step 4: ruff, mypy, tests green; commit** `feat: age, excerpt and theme on the ideas list`.

*(Do Task 4 before Task 3 Step 4; Task 3's component tests use fixtures and do not need the backend.)*

### Task 5: Fold component

**Files:**
- Create: `web/src/components/Fold.tsx`, `web/src/components/Fold.test.tsx`
- Modify: `web/src/styles.css`

**Interfaces:**
- Produces: `Fold({ title: string; status?: string; attention?: boolean; defaultOpen?: boolean; children })` rendering `<details>` whose `<summary>` shows title, a muted status and an attention dot; children stay mounted when closed.

- [ ] **Step 1: Failing tests**: summary shows title and status; `attention` renders an element with `aria-label="needs attention"`; children are in the DOM while closed; clicking the summary opens it.
- [ ] **Step 2: Run, confirm fail; implement; run, tsc, eslint.**
- [ ] **Step 3: Add shared styles** (`.fold`, `.fold-summary`, `.fold-status`, `.fold-attn`) using existing colour tokens, light and dark.
- [ ] **Step 4: Commit** `feat: shared Fold section`.

### Task 6: Fold the Admin panels

**Files:**
- Modify: `web/src/pages/AdminPage.tsx`; panel components that need to report status (`FieldWarnings`, `FactsLedger`, `DeadSeries`, `DeadCards`, `WishGaps`, `Papercuts`, `PruningReview`, `Retyped`, `CirclePeople`, `ShipClockPanel`, `TasteLedger`, `BoxPetHubCard`) gain an optional `onStatus?: (s: { text: string; attention: boolean }) => void` prop.
- Test: `web/src/pages/AdminPage.test.tsx`

**Interfaces:**
- Consumes: `Fold` (Task 5). Produces: every panel below the review card rendered inside a `Fold` with a status line; the add form, filters, bulk bar, ideas list and undo/forget-token bar each in a `Fold` too.

- [ ] **Step 1: Failing tests**: with the page loaded, each of the 13 panel titles is present as a closed heading; a panel reporting `attention: true` shows the mark; the review card is the first content element after the header.
- [ ] **Step 2: Run, confirm fail; implement** the wrapping and the `onStatus` calls (status text examples: "3 need a look", "none", "approval 47%"); order folds with attention first.
- [ ] **Step 3: Run existing AdminPage tests** (they may need to open a `Fold` before querying; adjust tests, not behaviour), tsc, eslint.
- [ ] **Step 4: Commit** `feat: Admin panels as folded headings with status`.

### Task 7: Inbox as a card

**Files:**
- Modify: `web/src/pages/InboxPage.tsx`; Test: `web/src/pages/InboxPage.test.tsx`

**Interfaces:**
- Consumes: existing `actOnCapture`, `CaptureAction`. Produces: one item at a time with "n of N", buttons Make task, Archive, Dismiss and keys `t`, `a`, `d`; the rest of the queue folded under "Waiting (N)".

- [ ] **Step 1: Failing tests**: shows only the first item and its count; each button/key calls `actOnCapture` with the right action and advances; a failed call keeps the item and shows the problem.
- [ ] **Step 2: Run, confirm fail; implement; run, tsc, eslint; commit** `feat: Inbox one item at a time`.

### Task 8: Backlog rows

**Files:**
- Modify: `web/src/pages/BacklogPage.tsx`; Test: `web/src/pages/BacklogPage.test.tsx`

- [ ] **Step 1: Failing tests**: the add-task form is inside a closed `Fold`; each task is one compact row; Cancel and its confirm are only reachable through a per-row "more" control; the existing cancel/confirm tests still hold after opening it.
- [ ] **Step 2: Run, confirm fail; implement; run, tsc, eslint; commit** `feat: Backlog compact rows and folded add form`.

### Task 9: Dev folds

**Files:**
- Modify: `web/src/pages/DevPage.tsx`; Test: `web/src/pages/DevPage.test.tsx`

- [ ] **Step 1: Failing tests**: the four counters render open; `DevChart`, `MergedTotalChart`, `ClaudeUsageSection` and `AgentYieldSection` each sit in a closed `Fold` with a one-line status.
- [ ] **Step 2: Run, confirm fail; implement; run, tsc, eslint; commit** `feat: Dev charts as folded headings`.

### Task 10: Look, full check and deploy

**Files:** Modify `web/src/styles.css`.

- [ ] **Step 1: Consistency pass** over spacing, headings and button weight on the four pages (primary action visually dominant); check light and dark by eye at phone width using the pre-installed Chromium and Playwright screenshots.
- [ ] **Step 2: Run** the whole web suite once (`npx vitest run`), `npx tsc --noEmit`, `npx eslint .`, and the backend files touched by Task 4.
- [ ] **Step 3: Open the PR, merge it, deploy** with `sudo -u homeserver-runner bash /opt/homeserver/deploy/deploy.sh <sha>`, then confirm `/health` is 200 and the Admin page loads on the live hub.
- [ ] **Step 4: Report** to the owner with screenshots; do not close any issue.
