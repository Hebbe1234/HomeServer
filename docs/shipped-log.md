# Shipped log

A Sunday job (`src/homeserver/shipped_job.py`) turns the week's merged PRs (`github / merged_pr`
records) into a few plain sentences and stores them as one `shipped / shipped_week` record per ISO
week. Parent: #1088.

## Skip rules

A PR is left out when any of these holds (`src/homeserver/shipped.py`):

- the title prefix (text before the first colon, bracket or space) is one of `chore`, `test`, `tests`,
  `ci`, `deps`, `docs`, `refactor`, `bump`;
- it carries the label `chore`;
- the author contains `dependabot`.

Only PRs merged in the 7 days before the run count. The rest are grouped by the title prefix; each
group becomes one sentence from the newest PR's cleaned title, plus "(+N more)" for the others. At
most 8 sentences are kept, newest group first.

## Area map

`AREA_PAGES` in `shipped.py` maps a lower-case title prefix to the web page where it lives, used as
the sentence link: day screen/day `#/`, edition `#/edition`, away `#/away`, admin `#/admin`,
access/exposure ledger `#/access`, backlog `#/backlog`, triage `#/triage`, inbox `#/inbox`, and the
source pages ark, circle, meter, weather, electricity, fuel under `#/s/<name>`. Prefixes not in the
map give a sentence without a link.

## Hub data panels

Two panels (#1232), both reading only the view `grafana_shipped` (kind, observed time and a count n):

- PRs merged per week (one row per `merged_pr` record).
- Sentences shown per week (the number of sentences in each `shipped_week` record).

The view never exposes PR titles, authors, labels, sentences or links, and `grafana_records` strips
the `title` from `merged_pr` records. The view is granted to `grafana_ro` in `deploy/grafana-view.sql`.

## Plain words

`deploy/shipped_plain.py` (cron, Sundays after the 08:00 job) asks Claude, with no tools, to explain
each sentence that has no plain text yet, using the matching commit messages, and posts it to
`POST /shipped/plain`. The card and `#/shipped` show the plain text when there is one.
