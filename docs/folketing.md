# Folketing watch: open-data terms and client

Parent idea: #1507. Source code: `src/homeserver/sources/folketing/`.

## Terms outcome (checked 2026-12-24): allowed

Source: "Conditions for use of the Danish Parliament's open data", the PDF linked from
<https://oda.ft.dk> (page <https://www.ft.dk/dokumenter/aabne_data>). ft.dk answers bots with
HTTP 403, so the PDF text was read from a Wayback Machine copy of
`https://www.ft.dk/-/media/sites/ft/pdf/dokumenter/aabne-data/conditions_for_use_-of_the_danish_parliaments-_open_data.pdf`.

Relevant passages:

- "The Danish Parliament grants a worldwide, free, non-exclusive and otherwise unrestricted right of
  use ... The data can be freely: copied, distributed and published, adapted and combined with other
  material, exploited commercially and non-commercially."
- "Access to the data in the Danish Parliament's open data catalogue is universal."
- "The use of these products must not burden the Danish Parliament's open data interface in an
  inappropriate or disproportionate manner."
- "When using the open data, the Danish Parliament must be acknowledged as the source."
- The data may not be used to suggest that the Parliament endorses the user; its logo may not be used.
- The Parliament may cut off users that burden the interface disproportionately, and may change the
  conditions.

Nothing forbids automated use. How the hub complies:

- One poll a day, only records updated since the last run (`opdateringsdato gt ...`), 100 per page
  with a 1 s pause between pages, a plain User-Agent without personal data.
- Attribution: anything shown to the owner that comes from this source names "Folketinget" as source.
- No logo, no endorsement claims; personal use only.
- Re-check the conditions if the poll volume ever grows; contact for questions: fo@ft.dk.

## API facts (verified 2026-12-24)

- Base `https://oda.ft.dk/api/`, OData v3, `$format=json`, no key. Lowercase Danish field names.
- `Sag` (case): `id`, `typeid` (3 = lovforslag), `statusid`, `titel`, `resume`, `nummer` ("L 11"),
  `afstemningskonklusion`, `opdateringsdato`; `$expand=Sagsstatus` gives the status text,
  `$expand=Sagstrin` the stages (`titel`, `dato`).
- `Afstemning` (vote): `id`, `konklusion`, `vedtaget`, `sagstrinid`, `opdateringsdato`.
- Next vote date = earliest `Sagstrin` dated today or later whose title contains "behandling".

## Reading it

- `GET /folketing` and MCP `get_folketing` return the same data: watched bills newest change first
  (title, number, stage, next vote date, matched topics, stage history). An empty list until the
  first poll found a match.
- The weekly review has `folketing_line`: "Folketinget: n sager rører dine emner, <title> er i
  <stage>, næste afstemning <date>" for bills whose stage changed in the review week, at most two
  named and "(+n flere)" for the rest; absent when nothing changed.

## Setting and Grafana

- `HOMESERVER_FOLKETING_TOPICS` (comma separated, default `elafgift,energi,registreringsafgift,bil,bibliotek,Aalborg,husleje`):
  case-insensitive substring match on title and summary. YNAB category names of four or more
  characters are added automatically. `HOMESERVER_FOLKETING_ENABLED=false` switches the source off.
- Hub data dashboard: "Folketing: stage changes per week" and "Folketing: watched bills and last
  poll". The `folketing` source is in the `grafana_records` view whitelist (`deploy/grafana-view.sql`);
  the records hold public bill data only.
- The wiki page is `Source-Folketing`.
