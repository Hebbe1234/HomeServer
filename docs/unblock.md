# Unblock desk

The Unblock desk is the short list of things only the owner can do, ranked by what finishing each
one switches on. Parent: #1489. It is read-only except for one button (Done, below).

## Ranking rule

`src/homeserver/unblock.py` takes every open GitHub issue labelled `needs-human` and scores it:

- minutes: 5 per checklist or numbered step in the body, clamped to 5-60 (`estimate_minutes`);
- kind: `decision` for titles starting "Human: decide" (a yes/no), else `task` (`classify`);
- unlocks: titles of open issues that say `Depends on #n`, plus siblings under the same
  `Part of #parent` that are not `needs-human` themselves (`unlocks`);
- order: unlocked issues per minute, highest first; on a tie decisions come before tasks, then the
  older issue, then the lower number. An item that unlocks nothing ranks last.

The top 3 are shown; change that with `UNBLOCK_LIMIT` (1-20). `GET /unblock` and the MCP tool
`get_unblock` return the items (number, title, age_days, minutes, kind, unlocks), a total line such
as "3 things, about 25 minutes, would switch on X, Y and Z" and `tinker_block`. A GitHub failure gives
an empty list and an `error` text, never a 500.

## The `parked` label

An issue the owner parks for good carries the label `parked`; the desk leaves it out.

## Tinker hour (read-only suggestion)

`tinker_block` is the best free 20-30 minute slot in the next 7 days, found from the calendar
snapshot: the earliest free evening slot between 19:00 and 21:00, else the earliest free slot in
weekday working hours. It never starts or ends inside the quiet hours (`UNBLOCK_QUIET_FROM_HOUR`,
default 22, to `UNBLOCK_QUIET_UNTIL_HOUR`, default 7). It is a suggestion only: nothing is ever
written to the calendar or to Todoist.

## Where it shows

- Admin page card "Unblock desk" (hidden when empty), with the tinker-hour line and a Done button
  per item (asks to confirm). Done calls `POST /unblock/{number}/done` (admin token required): it
  closes only an open `needs-human` issue (404 unknown, 409 otherwise) as completed with the
  comment "Done by owner via the Unblock desk", sets the board item to Done and writes an
  `unblock-done` row to the admin audit log.
- On Sundays the brief gets one line, "Waiting on you: <total line>.", only when the list is not empty.

## Hub data panel

"Unblock desk: open owner items per week" on the Hub data dashboard. A job at 08:10 local writes
the record `unblock / weekly` on Sundays (one per ISO week, so a re-run overwrites it) with
`count` (open owner items, not parked), `minutes` (their total estimate), `oldest_days` and
`closed` (closed through the desk in the past 7 days). No issue titles or numbers are stored.
The panel reads the whitelisted source `unblock` in the view `grafana_records` (`deploy/grafana-view.sql`).
