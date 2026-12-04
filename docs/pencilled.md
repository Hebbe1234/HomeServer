# Pencilled blocks

The hub suggests when to do your Todoist tasks: it places tasks that have a duration into the free gaps
of your calendar for the next two weeks. This is a read-only suggestion. Nothing is written to Todoist
or Google Calendar.

## Where it shows up
- **Day screen:** one dim, dashed line per block in the timeline (`Pencilled: <task>` with the time range),
  placed between the timed items. No new card; nothing is shown when there are no blocks for that day.
  Blocks of a task you complete disappear at once.
- `GET /today` (`pencilled`), `GET /pencilled`, the MCP tool `get_pencilled` and tentative events in the
  `.ics` feed.

## Settings
- `PENCIL_LABEL_DURATIONS`: default durations by Todoist label (for example `kort=15,dyb=90`), used for
  tasks without their own duration.
- The hidden label (`gemt`) is honoured: hidden tasks are never pencilled.

## Read-only guarantee
The code only reads the stored task and calendar snapshots. There is no endpoint that changes a block,
and the web app renders blocks as plain text lines (no buttons).

## Hub data panel
"Pencilled: suggested blocks per week" on the Hub data dashboard shows the number of blocks and the
total minutes, sampled every Monday into the record `pencilled/weekly` (view `grafana_records`). Task
titles are never stored in that record.
