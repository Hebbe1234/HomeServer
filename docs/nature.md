# Nature radar

Birds seen near home, from the open GBIF occurrence API (no key). Once a day the `nature` source fetches
the last two weeks of bird observations (classKey 212) inside a bounding box of `NATURE_RADIUS_KM`
(default 10) around the home coordinates and stores one record per species and ISO week
(`species_week`: species, week, count, nearest_km). A one-off backfill adds the same weeks of the
previous three years as `species_week_baseline`, which the `notable()` rule compares against.

## GBIF terms and lag
GBIF data is open (CC0, CC BY or CC BY-NC per dataset) and the occurrence search is free to use
politely; the hub calls it once a day and stores only counts, never observer names. Records reach GBIF
with a lag of about 10 days, so the line says "last two weeks", never "today", and the newest week is
always incomplete.

## Hub data panels
- "Nature radar: sightings and species per week": total sightings and distinct species per week, from
  `grafana_records` (source `nature`, kind `species_week`).
- "Nature radar: last run": last attempt and last success from `source_status`.
