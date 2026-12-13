"""Obligations the hub wants as Todoist tasks, and the pure reconciler that decides what to do.

Each rule is a pure function returning `Obligation`s (titles in Danish). `reconcile` compares the
obligations with the tasks Todoist still has and the `hub_task` rows and returns the actions:
one task per key, never a duplicate, close when resolved, and a key whose task the owner deleted
or closed by hand is snoozed and never re-created.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from homeserver.queries import LoanResult, ReservationResult, SourceStatusResult

LOAN_DUE_DAYS = 3
SOURCE_FAILING_HOURS = 24
BACKUP_OLD_HOURS = 36


@dataclass(frozen=True)
class Obligation:
    key: str
    title: str
    description: str
    due: date | None
    resolved: bool


@dataclass(frozen=True)
class HubTask:
    """A `hub_task` row; state is created, closed or snoozed."""

    key: str
    todoist_task_id: str | None
    state: str


@dataclass(frozen=True)
class Create:
    obligation: Obligation


@dataclass(frozen=True)
class Close:
    key: str
    todoist_task_id: str | None


@dataclass(frozen=True)
class Snooze:
    key: str


Action = Create | Close | Snooze


def library_obligations(
    loans: Iterable[LoanResult], reservations: Iterable[ReservationResult], today: date
) -> list[Obligation]:
    """Loans due within 3 days (or overdue) and reservations ready for pickup."""
    result: list[Obligation] = []
    for ln in loans:
        if ln.due <= today + timedelta(days=LOAN_DUE_DAYS):
            result.append(
                Obligation(
                    key=f"loan-due:{ln.id}:{ln.due.isoformat()}",
                    title=f"Aflever {ln.title} senest {ln.due.strftime('%d.%m.%Y')}",
                    description="Bibliotekslån der snart skal afleveres eller forlængesr.",
                    due=ln.due,
                    resolved=False,
                )
            )
    for rv in reservations:
        if rv.state == "ready":
            result.append(
                Obligation(
                    key=f"reservation-ready:{rv.id}",
                    title=f"Hent reservation: {rv.title}",
                    description="Reservationen ligger klar på biblioteket.",
                    due=rv.pickup_by,
                    resolved=False,
                )
            )
    return result


def source_failing_obligations(
    statuses: Iterable[SourceStatusResult], now: datetime
) -> list[Obligation]:
    """One obligation per source that has errors; resolved once it succeeded within 24 h."""
    result: list[Obligation] = []
    limit = timedelta(hours=SOURCE_FAILING_HOURS)
    for st in statuses:
        if st.last_error is None:
            continue
        failing = st.last_success is None or now - st.last_success > limit
        result.append(
            Obligation(
                key=f"source-failing:{st.source}",
                title=f"Kilden {st.source} fejler",
                description=f"Seneste fejl: {st.last_error}",
                due=None,
                resolved=not failing,
            )
        )
    return result


def backup_obligations(backup_age_minutes: float | None) -> list[Obligation]:
    """Backup older than 36 h. No backup measurement (backup not configured) gives nothing."""
    if backup_age_minutes is None:
        return []
    return [
        Obligation(
            key="backup-old",
            title="Backup er over 36 timer gammel",
            description=f"Seneste backup er {backup_age_minutes / 60:.0f} timer gammel.",
            due=None,
            resolved=backup_age_minutes <= BACKUP_OLD_HOURS * 60,
        )
    ]


def reconcile(
    obligations: Sequence[Obligation],
    existing_tasks: Iterable[str],
    hub_task_rows: Iterable[HubTask],
) -> list[Action]:
    """Actions to bring Todoist in line. `existing_tasks` are the ids of the still open tasks."""
    open_ids = set(existing_tasks)
    rows = {r.key: r for r in hub_task_rows}
    wanted: dict[str, Obligation] = {}
    for o in obligations:
        wanted.setdefault(o.key, o)

    actions: list[Action] = []
    for key, o in wanted.items():
        row = rows.get(key)
        if row is None:
            if not o.resolved:
                actions.append(Create(o))
        elif row.state == "created":
            actions.extend(_check_created(row, o.resolved, open_ids))
    # A created task whose obligation no longer exists is done.
    for key, row in rows.items():
        if key not in wanted and row.state == "created":
            actions.extend(_check_created(row, True, open_ids))
    return actions


def _check_created(row: HubTask, resolved: bool, open_ids: set[str]) -> list[Action]:
    if row.todoist_task_id is None or row.todoist_task_id not in open_ids:
        return [Snooze(row.key)]  # deleted or closed by hand: never re-create
    return [Close(row.key, row.todoist_task_id)] if resolved else []
