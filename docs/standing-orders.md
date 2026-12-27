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

## Registering a new kind

Write one function and make one call at the bottom of `standing_orders.py`:

```python
def my_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    return [Promise(key=f"my:{r.id}", kind="my", text="...", next_fire_at=r.due,
                    depends_on_source=None, link="/my")
            for r in repo.list_my_open()]

register_provider("my", my_promises)
```

Rules: return only open promises (closed, cancelled and fired ones are not promises); keep keys
unique and stable; only read, never write. A provider that raises is skipped and shown as an
error entry (`error=True`, key `error:<kind>`); the other providers still answer. Registering the
same kind twice raises `ValueError`.
