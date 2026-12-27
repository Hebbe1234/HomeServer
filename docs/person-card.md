# Person card

One page per person with everything the hub already holds under that name; no new data is
collected. Sections without data are left out (no empty headings).

- API: `GET /people?name=<name>` (first name, alias or full birthday name) or `GET /people/{id}`;
  MCP tool `get_person`. Unknown people, muted Circle people and guest mode all answer 404.
- Web: `#/p/<name>` (route `person`). Names link to it from the birthday note, the Circle list in
  Admin and the event details (when the event dossier names a birthday).
- Sections: birthday and age, open gift ideas, last seen and typical gap, three most recent events.
- Grafana: Hub data panel "Person card: views per day" reads the view `grafana_ui_card_day`
  (events per day, card and kind summed over devices; no device ids, no names) for card `person`,
  kind `view`.
- The wiki page is `Person-card`.
