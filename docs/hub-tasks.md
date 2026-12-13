# Hub-made Todoist tasks

The hub can file a Todoist task for something that needs doing (a library loan due, a reservation
ready, a source failing for 24 h, a backup older than 36 h) and close it when the condition clears.
Tasks carry the label `hub` and a `hub-key: <key>` line in the description. A task the owner
deletes or completes by hand is snoozed and never re-created.

Everything is off by default. Settings (env, prefix `HOMESERVER_`):

- `HUB_TASKS_ENABLED` (default false) runs the reconciler every `HUB_TASKS_MINUTES` (30). Needs `TODOIST_TOKEN`.
- `HUB_TASKS_DRY_RUN` (default **true**) only logs what would be created or closed (warning level, "hub tasks dry run, would ...").
- `HUB_TASKS_RULE_LIBRARY`, `HUB_TASKS_RULE_SOURCE_FAILING`, `HUB_TASKS_RULE_BACKUP` (default false) switch each rule on.
- `HUB_TASKS_PROJECT_ID` (blank: Inbox).

A Todoist read error aborts the run; a failed create or close leaves the state unchanged and is
retried next run. A task Todoist already has for a key is adopted, so no duplicates appear.

## Seeing them

- The Day screen marks a task carrying the `hub` label with a small gear (`/today` items have a `hub` flag).
- Grafana, Hub data dashboard: "Hub tasks: created, closed and snoozed per rule" (view `grafana_hub_task`: rule, state, times; never the key or the Todoist task id).
