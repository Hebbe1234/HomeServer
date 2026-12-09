# Slow drive explainer

A nightly job (`src/homeserver/slow_drives_job.py`) looks at the last 30 days of commute samples and
stores one `commute / slow_drive` record for every drive that was clearly slower than usual, together
with the most likely cause. Parent: #1078.

## What is a slow drive

A sample is slow when its commute verdict is `slower` or `much_slower`. The verdict compares the drive
time with the median of the same direction, weekday and 30-minute slot (holiday samples are excluded
from that median). `learning`, `normal` and `lighter` never count. Minutes lost = sample minus that
median.

## Causes, in priority order

The first match wins: event, then weather, then day kind.

1. **Event** (`cause_kind = event`): a What's on event at a big venue (Gigantium, AKKC, Nordkraft,
   Skraaen) that starts 15 to 90 minutes after the sample, or that ended up to 45 minutes before it
   (events without an end time are assumed to last 2 h 30 min). Label: "title at Venue HH:MM".
2. **Weather** (`weather`): snow (WMO snow codes), or temperature at or below 0 C with any
   precipitation ("snow or ice"), or precipitation of 1 mm per hour or more ("rain").
3. **Day kind** (`day_kind`): the sample date is a holiday or a bridge day.
4. **No known cause** (`none`): nothing matched. It is shown quietly, never guessed.

Missing weather or events just mean the cause falls back to the next rule.

## Hub data panels

The Hub data dashboard has two panels (#1221), both reading only the view `grafana_slow_drive`
(observed time, direction, minutes lost, cause kind, venue; the cause label is left out because it can
carry an event title):

- Slow drives per week by cause kind.
- Minutes lost by venue (event causes only).

The view is granted to `grafana_ro` in `deploy/grafana-view.sql`.
