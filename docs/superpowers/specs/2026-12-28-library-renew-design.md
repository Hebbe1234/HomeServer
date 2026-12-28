# Renew library loans from the UI: design

Status: approved by the owner in chat, 2026-12-28.

**Intent.** Renew a borrowed book from the Library page without visiting the library's site.
This reverses the "no renewing" non-goal in `2026-11-23-library-design.md`, for renewal only.

**Goals.**
- A Renew button on each loan marked renewable.
- One tap renews that one book and the page shows the new due date.
- A refusal (reserved, maximum reached, ...) is shown with its reason, and so is a
  "renewed" answer whose due date did not move.

**Non-goals.** Renew all, automatic renewal, renewing from MCP or Claude, reservations.

**Constraints.** A click makes one login and one renewal request, with no retry. A rejected
login stops further attempts (the existing latch). Card and PIN never reach logs, errors or
responses. Guest mode cannot renew. Access otherwise follows the hub's normal write rule
(as for completing a task).

**Approaches.** (A) Renew in the hub through the data API the hub already logs in to (chosen).
(B) Link to the library's site: no write risk, but still a manual login and search.

**How.** `POST /library/loans/{loan_id}/renew`. The library source logs in, calls
`POST {base}/external/785100/patrons/patronid/loans/renew/v2` with `[loanId]`, re-reads loans
and reservations in the same session and stores the new snapshot. The endpoint and response
(`[{loanDetails, renewalStatus: [..]}]`) are taken from the generated client in
`danskernesdigitalebibliotek/dpl-react`; it has not been tried against the live account, so
tests use a fake library and the first real tap is the first live test.
