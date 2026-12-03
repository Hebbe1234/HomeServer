# Tripwires

Tell Claude "let me know when ..." and the hub keeps watch. A tripwire is a rule over the latest value
of one source field (for example `petrol under 12.50`). It is created with the MCP tool `add_tripwire`
or `POST /tripwires`, listed with `list_tripwires` and removed with `cancel_tripwire`.

## Vocabulary
A rule is `source`, `field`, a comparator (`<`, `<=`, `>`, `>=`, `==`), a threshold and optionally
`for_hours` (the condition must hold that long). Only these fields exist:
`fuel.petrol_dkk_per_liter`, `electricity.dkk_per_kwh`, `whats_on.upcoming_events`,
`whats_on.upcoming_films`, `library.days_to_next_due`, `library.overdue_count`,
`library.ready_count`. Anything else is rejected with a message listing the allowed values.

- **set**: the rule exists (`created_at`).
- **fired**: the condition held; the tripwire records `fired_at` and the observed value. A rule with
  `rearm` can fire again.
- **cancelled**: removed by the owner (`cancelled_at`).

## Examples
- "petrol under 12.50": `fuel.petrol_dkk_per_liter < 12.5`.
- "electricity above 3 kr for two hours": `electricity.dkk_per_kwh > 3` with `for_hours` 2.

## Where a firing shows up
The Day note, the daily brief and the `.ics` calendar feed.

## Hub data panel
"Tripwires: set vs fired per week" on the Hub data dashboard reads the `grafana_tripwire` view, which
exposes source and timestamps only (never the rule text, predicate or fired value).
