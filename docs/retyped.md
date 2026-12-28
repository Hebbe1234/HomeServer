# Retyped

Retyped (#1080) spots the same instruction that you type again and again to the coding agents, so it
can be turned into something permanent. It is off by default.

The Admin section is there whenever the feature is on. With no patterns it says so, together with
the date of the last scan.

## What is read

- Only your own typed prompts: the user messages in the private Claude Code transcript copy that the
  Claude usage source already keeps on the box (`HOMESERVER_CLAUDE_USAGE_DIR`).
- Skipped: tool results, system reminders, slash-command wrappers, interrupt markers, sidechains, and pasted blocks
  (messages over 600 characters or with fenced code).
- Everything is local. Nothing leaves the machine and nothing is sent to a model; clustering is token
  similarity only.

## What is kept

Per candidate pattern (table `retyped_pattern`): a fingerprint, count, first and last seen, a status
(`new`, `accepted`, `dismissed`), an editable draft line, and at most two quotes of 120 characters
each. No other prompt text is stored. A pattern needs 3 or more occurrences in 3 different ISO weeks
within the last 28 days.

## What Grafana sees

The view `grafana_retyped_pattern` has status, count, first seen and last seen only: no fingerprint,
quote or draft text. The Hub data panels "Retyped: patterns by status" and "Retyped: new patterns over
time" use it. A test asserts the view has no text columns besides the status.

## Switching it off

Set `HOMESERVER_RETYPED_ENABLED=false` (the default) and restart the hub: the weekly job then reads
nothing. To forget what was stored, run `DELETE FROM retyped_pattern;`.
