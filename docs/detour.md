# Detour price

Which Todoist errands cost almost nothing on the drive home today (#1553). A place table (from YNAB
payees plus one OpenStreetMap lookup per new name) gives each errand a coordinate; on work days from
15:00 an afternoon job asks TomTom for the drive home with that place as a waypoint and stores one
`detour / detour` record per place per day (`extra_seconds`, `extra_metres`).

## Where it shows

- `GET /detour` and the MCP field `detours` on `get_commute`: errands whose detour is at or under
  `DETOUR_THRESHOLD_MINUTES`, places within ~150 m grouped as one stop.
- Day screen, "Today & home" page (#1672): one quiet card, "Netto: +3 min on today's drive home, 4
  errands in one stop". Hidden when `/detour` is empty (before 15:00, days off, no TomTom data).
  Private: hidden in guest mode because it names errands. No tap-to-complete (kept simple on purpose).
- Daily brief: one heads-up line with the cheapest detour, "Detour: Netto +3 min on the drive home, 4
  errands in one stop." (priority between the errand walk and the Unblock line; dropped when there is
  none).

## Hub data panels

Two panels on the Hub data dashboard read the whitelisted `detour` source through `grafana_records`:
places priced per day (and how many were cheap), and the median extra minutes per day. Counts and
minutes only, no place names.
