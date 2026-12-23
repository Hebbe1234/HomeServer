# Dark launches

Optional features that `main.py` only registers when some settings are present are listed in
`src/homeserver/dark_launches.py` (`ENTRIES`). `evaluate(settings, parked)` is pure: per entry it
says whether the feature is registered, or dark with the missing setting names (never values).

- `HOMESERVER_DARK_LAUNCH_PARKED`: comma separated entry names parked on purpose. They are
  reported with `parked=true` and are not counted as dark.
- At start-up the app stores one record per entry in the source `dark_launches`, kind
  `snapshot`, key `<name>|<local date>`. Re-running on the same day overwrites that day's record.
  The payload holds `registered`, `missing`, `parked`, `owner_step`, `first_dark`, `dark_days`
  (days since the current dark streak began) and `regressed` (dark now, registered in an
  earlier snapshot).
- The Hub data dashboard shows the latest snapshot per entry, plus the number of dark entries and
  the longest dark over time (view `grafana_dark_launch`, no setting names).
  Wiki page: Source-Dark-launches.
- Adding an optional source: add an `Entry` here; the guard test in
  `tests/unit/test_dark_launches.py` fails when the entry and `main.py` disagree.
- `GET /dark-launches` and the MCP tool `get_dark_launches` return the dark entries of the newest
  snapshot (name, missing setting names, `dark_days`, `regressed`, `owner_step`, `issue`), the
  `parked` count and a one-line `total`. With no snapshot the list is empty with a message.
- The Housekeeping page shows a "Built, not running" section (hidden when nothing is dark). The
  weekly review has one `dark_launch_line` only when the set of dark entries changed since the
  week before (newly dark, no longer dark); the first week with a snapshot has no line.
