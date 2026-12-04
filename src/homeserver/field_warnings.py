"""Quiet failure sentinel, read side: the fields a source has stopped filling right now.

Runs `evaluate_fill` over each field's `field_fill` history. Output is bounded so the status
surfaces (sources status, MCP, Night shift, Admin) stay short even if everything breaks at once.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.field_fill import BASELINE_WINDOW_DAYS, evaluate_fill
from homeserver.store.repo import Repository

MAX_WARNINGS = 20
MONEY_SOURCES = frozenset({"ynab"})  # money data alerts after 2 bad days, the rest after 3
DEFAULT_BAD_DAYS = 3
MONEY_BAD_DAYS = 2


@dataclass(frozen=True)
class FieldWarning:
    source: str
    field: str
    days: int  # consecutive days the field has been mostly empty
    baseline: float  # its usual fill rate, 0..1

    @property
    def text(self) -> str:
        unit = "day" if self.days == 1 else "days"
        return (
            f"{self.source}: {self.field} empty for {self.days} {unit}, "
            f"was {round(self.baseline * 100)}% filled"
        )


def get_field_warnings(repo: Repository, settings: Settings, clock: Clock) -> list[FieldWarning]:
    """Degraded fields, ordered by source and field, at most MAX_WARNINGS."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    since = today - timedelta(days=BASELINE_WINDOW_DAYS + 10)
    history: dict[tuple[str, str], list[tuple[date, int, int]]] = {}
    for row in repo.list_field_fill(since):
        history.setdefault((row.source, row.field), []).append((row.day, row.filled, row.total))
    found: list[FieldWarning] = []
    for (source, name), rows in sorted(history.items()):
        bad = MONEY_BAD_DAYS if source in MONEY_SOURCES else DEFAULT_BAD_DAYS
        verdict = evaluate_fill(rows, today, bad_days=bad)
        if verdict.status == "degraded" and verdict.baseline is not None:
            found.append(FieldWarning(source, name, verdict.run, verdict.baseline))
    return found[:MAX_WARNINGS]
