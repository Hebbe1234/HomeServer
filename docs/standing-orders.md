# Standing orders

One registry of everything the hub has promised to do for the owner (epic #1600). Code:
`src/homeserver/standing_orders.py`.

`list_promises(repo, now, settings)` returns one `Promise` per open promise across all registered
providers, sorted by `next_fire_at` (promises without a time last). It only lists; it never
repairs anything.

## Promise

| Field | Meaning |
| --- | --- |
| `key` | Unique id, `<kind-ish>:<id>` |
| `kind` | The provider that returned it |
| `text` | Owner-facing words |
| `next_fire_at` | Earliest time it can fire, or `None` when it depends on data |
| `depends_on_source` | Source whose freshness the promise needs, or `None` |
| `link` | Where the owning feature lives, or `None` |
| `error` | `True` only for the stand-in entry of a provider that raised |

## Registered kinds

| Kind | Feature | Open means | `next_fire_at` |
| --- | --- | --- | --- |
| `tripwire` | `tripwires.py` | not cancelled, and not fired or re-arming | rest end of a re-arming tripwire that fired, else none |
| `cooling_off` | `cooling_off.py` | drawer item without an outcome | start of the decision day |
| `rhythm` | `rhythms.py` | overdue and not muted | last seen plus the typical interval |
| `tap_timer` | `tap.py` | timer tap not undone, due less than 24 h ago | the due time |
| `hub_task` | `hub_tasks_job.py` | `hub_task` row in state `created` | none |

Not yet registered (module absent on master): letters to future me, loan ledger, finite counts.

## Nightly check and verdicts

`standing_orders_check.py` runs nightly (05:35 local, job `standing_orders`) and stores one verdict
per promise key in `standing_order_verdict` (`since` = when the verdict last changed, `checked_at`
= last night checked). Report only, nothing is repaired.

| Verdict | Meaning |
| --- | --- |
| `armed` | nothing wrong found |
| `waiting_on_stale_source` | `depends_on_source` is stale under the normal source freshness rule |
| `overdue` | `next_fire_at` is in the past and it has not fired (`rhythm` is exempt: it only exists once due) |
| `orphaned` | its source is not registered, its provider failed, or its owning row was deleted |

A key that vanished because its row was closed, fired or cancelled is dropped; one whose row no longer
exists stays as `orphaned`. `GET /standing-orders` and MCP `get_standing_orders` evaluate the
promises on each read (the stored rows only supply `since`), so an answered or postponed item shows at
once. Rhythms are the exception: finding them replays the task history (seconds), so reads use last
night's rhythms minus those muted or restarted since (`READ_PROVIDERS`). They are grouped by kind (`groups`, `not_armed`); an empty hub gives `groups: []`.

## Completeness

`tests/unit/test_standing_orders_completeness.py` fails when a table with a `due_at`, `remind_at` or
`next_fire_at` column is in neither `TIMER_TABLE_PROVIDERS` (table -> registered kind) nor
`TIMER_TABLE_ALLOWLIST` (table -> reason) in `standing_orders.py`.

## Registering a new kind

Write one function and make one call at the bottom of `standing_orders.py`:

```python
def my_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    return [
        Promise(
            key=f"my:{r.id}",
            kind="my",
            text="...",
            next_fire_at=r.due,
            depends_on_source=None,
            link="/my",
        )
        for r in repo.list_my_open()
    ]


register_provider("my", my_promises)
```

Rules: return only open promises (closed, cancelled and fired ones are not promises); keep keys
unique and stable; only read, never write. A provider that raises is skipped and shown as an
error entry (`error=True`, key `error:<kind>`); the other providers still answer. Registering the
same kind twice raises `ValueError`.

## Web page, Day note and Grafana

- `#/s/standing-orders` (linked from the admin page) lists every promise: text, next time it can fire and the verdict badge; a row opens the owning feature through `link`.
- The Day screen shows one line, "N promises are not armed", linking to the page; nothing when all are armed.
- Hub data dashboard: three panels over the view `grafana_standing_order` (kind, verdict, source waited on, since, last check; never key, text or link): verdict changes per week, promises by verdict, and the not-armed list.
