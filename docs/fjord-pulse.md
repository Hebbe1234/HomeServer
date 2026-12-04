# Fjord pulse

Water level and temperature from DMI's open oceanographic observation API (tide gauges around the
Limfjord and Aalborg). Part of epic #853. This page covers the client and source; the storm-surge rule,
API and Day line (#990) are in the README; the Hub data panels (#991) are below.

## DMI terms (re-read 2026-12-04)
Source: https://www.dmi.dk/friedata/dokumentation/terms-of-use (the linked
`opendatadocs.dmi.govcloud.dk/Terms_of_Use` returned HTTP 404 on 2026-12-04, so the dmi.dk page is the
reference).

- Licence: Creative Commons CC BY 4.0. Sharing and adapting are allowed for any purpose. Credit DMI,
  link the licence and say if changed. We never imply DMI endorses the hub.
- No API key and no registration needed.
- No numeric rate limit, but DMI watches traffic and may throttle misuse. Asked for: filters, no
  unnecessary polling, poll at the data's update cycle. Observations arrive every 10 minutes, so we
  poll every 10 minutes, one request per station, with a `datetime` filter.
- Data is "as is", raw and not quality assured, and may be corrected later. Availability is not
  guaranteed and terms may change.
- Honest `User-Agent`: `HomeServer-personal-hub (single household, 10-minute poll)`.

## Endpoint
`GET https://opendataapi.dmi.dk/v2/oceanObs/collections/observation/items` with `stationId`,
`datetime=<start>/..`, `sortorder=observed,DESC`, `limit=200`. Answers a GeoJSON FeatureCollection; each
feature has `properties` `{stationId, parameterId, value, observed}`. Verified 2026-12-04.

## Stations
| Station | Id | Parameters kept | Note |
| --- | --- | --- | --- |
| Alborg Ost I | 20302 | `sea_reg` (water level, cm) | main gauge |
| Logstor Havn | 20423 | `sea_reg`, `tw` (water temperature, deg C) | `tw` is stale (last 2013), so skipped |

Other nearby gauges with `tw`: Hobro Havn I/II (20566, 20567), Rønbjerg Huse Havn (20412),
Udbyhøj Havn II (22009). Change them with `FJORD_STATIONS` (`20302:sea_reg,20423:sea_reg+tw`).

## Source `fjord`
Settings: `FJORD_STATIONS`, `FJORD_INTERVAL_MINUTES` (10), `FJORD_MAX_AGE_MINUTES` (30, staleness of the
source), `FJORD_VALUE_MAX_AGE_MINUTES` (120, how old a value may be and still be stored).

Records are kind `observation`, external id `station:parameter:time`, payload
`{station, parameter, value}`. A poll stores every value of the last two hours, so a missed run is
made up and repeats are idempotent. A station with no recent value is skipped; any failed request or
malformed payload raises and stores nothing from that poll.

## Grafana
The Hub data dashboard has two panels, `Fjord: water level (cm)` and `Fjord: water temperature (C)`, one line per station, from `grafana_records` (source `fjord` is whitelisted in `deploy/grafana-view.sql`). After a deploy re-run `deploy/grafana-db-reader.sh` so the view picks the source up.
