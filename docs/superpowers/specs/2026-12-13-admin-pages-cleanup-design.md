# Admin, Inbox, Dev and Backlog cleanup, and papercuts as a quick-change channel

Date: 2026-12-13. Status: draft for owner approval.

## Intent and why

The owner finds the Admin, Inbox, Dev and Backlog pages overwhelming. Two causes, in the owner's words:
there is too much on screen at once, and it is hard to tell what each section is for. The owner opens
these pages mostly to approve or reject ideas. Today Admin stacks 13 unrelated panels (add form, box pet,
field warnings, facts ledger, dead series, dead cards, wish gaps, papercuts, pruning review, Retyped,
circle people, ship clock, taste ledger) above the ideas list, then filters, bulk actions and a long list
of rows each with five equally weighted buttons.

Papercuts are meant to be the owner's quick way to record changes they want as they notice them. Today they
are an observation log that files an issue only after a cluster recurs in three distinct weeks, and nothing
acts on a filed issue. That does not serve the stated purpose.

## Goals

- Opening Admin shows the thing the owner came for, ideas to decide, and nothing else competing with it.
- Every other panel is findable, one line each, with a status that says whether it needs attention.
- Approving an idea is one action and always means approve plus `auto-breakdown`.
- Inbox, Backlog and Dev get the same calm treatment and the same visual language.
- A logged papercut becomes a pending item the owner can approve on Admin in one press; nothing is acted on before that.

## Non-goals

- No change to what any panel computes, to bulk actions, undo, edit, children, the taste ledger or
  the admin token flow. Only placement, folding and styling change.
- No new backend for the review card; it uses the existing admin idea actions.
- No redesign of the Day screen or the other source pages.
- No rebuild of the four pages from scratch.

## Anti-goals

- A view that hides something needing the owner (a warning must be visible from its folded heading).
- A decision that is easier to make by accident than before (one key per decision needs a visible undo).
- Pages that look different from each other after the change.

## Constraints

- Existing stack: React pages under `web/src/pages`, shared `adm-*` classes in `web/src/styles.css`,
  admin actions in `src/homeserver/api/admin.py`, tests alongside each page.
- The app already has a one-at-a-time card stack with keyboard shortcuts (`TriageCard`, `useTriage`);
  the ideas card follows that pattern.
- The hub treats the server's own address as untrusted LAN; agents call it with a bearer token.
- Repo workflow: trunk based, PRs, tests first, only the checks the change can affect, manual deploy.

## Approaches considered

1. Ideas review first, then the other pages (chosen). Biggest relief first, can stop at any point;
   pages briefly differ in style between steps.
2. A shared restyle of all four pages first. Consistent from the start but delays the part that matters
   and risks breaking pages that share the classes.
3. Rebuild the four pages. Cleanest result, largest risk, carries a lot of tested behaviour.

For separating Admin's panels the owner chose folded headings on one page (B) over tabs (A): everything
stays on one page, each panel is a closed one-line heading with a short status.

For papercuts the owner chose to file each one immediately into the pipeline over routing it through the
review card or keeping the recurrence rule.

## Design, as decided by the owner

Admin
- Opens on the ideas review: one big card (title, short description, age, theme, "1 of N" progress).
- Buttons: Approve (always sets `auto-breakdown`; there is no approve-only), Park, Reject. Keys A, R, P.
  After a decision the next card appears. Undo remains reachable.
- Below the card, every other panel is a folded heading with a one-line status, for example
  "Field warnings, 3 need a look" or "Papercuts, 4 logged". Panels needing attention are visibly marked.
- Filters, bulk actions, add idea and undo are folded away, not removed.

Papercuts
- Each logged papercut is filed as a GitHub issue at once, labelled `papercut` only (never `auto-breakdown`),
  with the screen, device and recent-tap context the job already builds. No agent acts on it yet.
- Filed papercuts join the same review card as ideas, badged "Papercut". Approve (adds `auto-breakdown`)
  is the only thing that sends one to the agents; Reject closes it; Park holds it. Owner decision: nothing
  papercut-related is effectuated without approval on the Admin page.
- The three-week recurrence gate is removed from filing.
- The issue body quotes the owner's note as a description of a wanted change, so an agent never reads it as instructions.

## Calls made without the owner (marked as mine)

- Inbox: same one-item-at-a-time card with Make task, Archive, Dismiss.
- Backlog: add-task form folded; tasks as compact rows; Cancel and its confirm behind a "more" menu.
- Dev: four counters stay; the two charts, Claude usage and agent yield become folded headings with a one-line summary.
- Clustering is kept only to flag repeats on the Papercuts heading; it no longer gates filing.
- Panel order below the card follows urgency (needs-attention first), then the current order.
- Delivery order: ideas review, then folded Admin panels, then Inbox, then Backlog and Dev, then papercuts.

## Calls made after the builder review (mine, to be checked by the owner)

- Approve is two existing calls: `approve`, then `auto-breakdown` with `enabled=true` forced (never a blind
  flip, so an idea that already carries the label is not switched off). The card groups both as one
  decision; Undo reverses the whole decision, and a partial failure shows an error and keeps the card.
- The "no new backend" non-goal is relaxed to: no new action endpoints. The existing ideas list may gain
  read-only fields (age from the issue's creation time, a short body excerpt, theme derived from labels).
- Review queue: ideas and papercuts with status `inbox`, oldest first; epics and `needs_human` ideas are shown with a
  badge and may be approved like any other. Parked ideas stay in the folded list.
- Reject on `R` is instant with no comment prompt and no confirmation. It leaves a toast with Undo, which
  reopens the issue. The existing reject-with-reason stays available from the folded list.
- Because approval gates everything, no cap on open papercut issues is needed; text from any caller can only create a pending item.
- Papercut filing runs in a background job every few minutes, not in the request. Each papercut stores the
  issue number once filed (new column and migration) and is retried if GitHub fails, so logging never
  depends on GitHub being up. De-duplication is per papercut, not per cluster.
- The weekly three-week job is retired. Papercuts logged before the deploy are not backfilled, so no
  flood of issues on day one; only new ones are filed. (The four from 2026-12-09 can be filed by hand.)
- Folded panels stay mounted and keep fetching their own data as they do today, so a heading can show its
  status and a "needs attention" mark while closed. No new batched status endpoint.

## GitHub performance and the "rejected ideas come back" bug (owner request, approved with the design)

Owner report: rejecting a handful of ideas in a row makes them reappear in the list.

Likely cause, from reading the code (to be proven with a failing test before the fix, not yet reproduced):
the page re-fetches the whole open `idea` list from GitHub every 60 seconds and after refreshes. A guard
(`epoch`) drops only fetches that started before the latest click. A fetch that starts after the last click
but before GitHub has finished or propagated the closes (each reject is a read, a write and a comment on the
server, and several are in flight at once) returns the "rejected" ideas as still open and the page accepts it.

Requirements:
- A decision the owner has made is never undone on screen by a stale list. Decided issues are remembered
  client-side and filtered out of any server list for a couple of minutes, or until the server list
  confirms they are gone; a failed action removes them from that set.
- Reject, Approve and Park stay fast: no extra blocking GitHub calls added to the request path; board
  syncing stays after the response; the review card never waits on GitHub to show the next card.
- Rejecting five in a row must produce five closes and zero reappearances (test with delayed list responses).
- Keep GitHub requests per page view low: no new per-card fetches; read-only fields come from the list call.

## Left to the builder

- Exact status text per folded panel, and how a panel reports "needs attention".
- Component structure for the shared folded section and the shared review card.
- Visual details (spacing, type, colour) within the existing styles and light/dark behaviour.
- How a papercut with no text or screen is filed, and de-duplication of the same papercut logged twice.
- Test layout per page, using the existing page tests as the base.
