# Welfare watch

A dead man's switch for the hub (epic #586). Off by default (`HOMESERVER_WELFARE_ENABLED=false`).

## What it does

Every 15 minutes (`welfare_check_minutes`) the hub looks at the latest sign of life from presence,
Todoist completions, check-ins, GitHub merges, Claude usage, Garmin and your own "I'm fine" tap.
Away windows (trips) and a snooze count as signs, so coming home does not nudge at once.

- After `HOMESERVER_WELFARE_NUDGE_AFTER_HOURS` (36) of silence the state becomes `nudge`.
- If still silent `HOMESERVER_WELFARE_ALERT_AFTER_HOURS` (12) after the nudge it becomes `alert`.
- Each of the two fires once per episode. A fresh sign of life returns the state to `ok`.

The state (`welfare_state` table, one row) survives restarts, so a restart never repeats a message.
It is saved before the command runs.

## What is sent, and to whom

Nothing leaves the hub except the one command you configure in `HOMESERVER_WELFARE_NOTIFY_CMD`.
It is run with `bash -c` and receives the text in the environment variable `WELFARE_MESSAGE`:

- nudge: "HomeServer welfare: no sign of life seen for a while. Open the Day screen and tap
  'I'm fine'."
- alert: "HomeServer welfare ALERT: still no sign of life after the nudge. Please check on the
  owner."

No data, timestamps or signal names are included. Who receives it is decided by your command.

## Dry run

`HOMESERVER_WELFARE_DRY_RUN` defaults to `true`: the message is only logged (warning level) and
the command is never executed. Set it to `false` only after choosing the contact and channel.
A failing or slow command (30 s limit) is logged and never breaks the scheduler.

## API and Day screen

- `GET /welfare/status`: `enabled`, `state` (ok, nudge, alert), `since`, `hours_since_last_sign`,
  `last_signal`, `snooze_until`.
- `POST /welfare/ok`: "I'm fine". Stores a sign of life and resets the state to `ok`.
- `POST /welfare/away` with `{"until": "YYYY-MM-DD"}`: snooze the watch until that date (start of
  the day, local time zone, at most 90 days ahead). Silence is counted from then on.

All three sit behind the normal authentication (read scope for GET, additive write for POST). The
Day screen shows a calm "Are you OK? I'm fine" card only while the state is `nudge`; when the
watch is off or the state is `ok` nothing is shown. The Hub data dashboard has a "Welfare: state"
panel (level and since when, never the signals).
