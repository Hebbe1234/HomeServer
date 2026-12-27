# Moot detector

Parent idea: #1568. Once a night the hub compares each open Todoist task with the calendar, the
library loans and the film diary and stores at most one suggestion that a task is already done.
It never closes anything by itself.

## Evening triage card

The triage page (`/triage`, opened from the Day screen) shows one card above the task stack:
the task title, the reason ("event 'Koncert' ended 12 Dec"), **Luk** (completes the task in
Todoist through `POST /moot/{id}/close`) and **Behold** (`POST /moot/{id}/keep`, the task is never
suggested again). With no open suggestion (`GET /moot` returns `{"moot": null}`) there is no card.

## Grafana

Hub data dashboard: "Moot: suggestions per week by signal" and "Moot: answers by signal"
(suggestions, accepted, kept, open), so a signal whose suggestions are mostly kept is visible and
can be retired. The view `grafana_moot` (`deploy/grafana-view.sql`) selects signal, status and the
created and answered times only: no task id, title or reason.

The wiki page is `Source-Moot`.
