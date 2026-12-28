# Human tasks in Todoist

`deploy/human_tasks_sync.py` makes a Todoist task in the project **Homeserver** (and only there) for
every open GitHub issue the owner can act on, and closes the task when the issue closes.

An issue becomes a task when it has the `needs-human` label and is not an idea (go/no-go decision),
not an `epic`, not labelled `waiting`, has no open "Depends on #n" / "Blocked by #n" issue, and has no
condition text the script cannot check ("only after", "once the", "after the ... merged/deployed").
Label `ready` overrides the dependency and condition checks when the step is actionable now.
Agents label an issue `needs-human` only for steps the owner can really do personally.

Run `python3 deploy/human_tasks_sync.py` to see the plan, add `--apply` to write. Cron (hourly):
`5 * * * * python3 /opt/homeserver/deploy/human_tasks_sync.py --apply >> /var/log/homeserver-agents/human-tasks.log 2>&1`.
State lives in `~/.local/state/human-tasks/state.json` (issue number to task id), so a task the owner
completes is never made again. Each task carries a `gh-issue: #n` line in its description.
