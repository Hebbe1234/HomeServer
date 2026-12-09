"""Pruning review: usage and cost per source and per screen, and a keep / mute / retire verdict.

`verdict` is pure. `build_pruning_review` gathers the 90-day rollups (exposure ledger, UI
engagement counts, run log) and applies it. Fetch minutes are not logged (runs have no end time),
so the cost side is failed runs and rows stored. Search hits are not attributed to a source in
any ledger, so a source's use is the MCP calls whose tool reads it.
"""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Literal

from homeserver.engagement import ACTION_KINDS, PROTECTED
from homeserver.store.repo import Repository

WINDOW_DAYS = 90
MIN_HISTORY_DAYS = 28  # younger subjects are always kept
MIN_RUNS = 10  # a source with fewer runs in the window is always kept
MIN_VIEWS = 20  # a screen with fewer views in the window is always kept
FAILURE_RATE = 0.5  # at least this share of failed runs counts as "many failures"
LOW_USE = 3  # fewer uses than this in the window counts as "barely used"

# Never pruned, even with zero use: backups, health, auth, runway and the run log itself.
EXEMPT = (
    frozenset(
        {"backup", "backups", "health", "auth", "runway", "run-log", "run_log", "sources", "mcp"}
    )
    | PROTECTED
)

Verdict = Literal["keep", "mute", "retire"]


@dataclass(frozen=True)
class Subject:
    kind: Literal["source", "screen"]
    name: str
    first_seen: date | None
    uses: int = 0  # source: MCP calls reading it
    views: int = 0  # screen
    actions: int = 0  # screen
    runs: int = 0  # source
    failed_runs: int = 0
    rows_stored: int = 0


@dataclass(frozen=True)
class Verdicted:
    verdict: Verdict
    reason: str


def verdict(s: Subject, today: date) -> Verdicted:
    """Decide for one source or screen. Exempt, then sample-size guards, then the rule."""
    if s.name in EXEMPT:
        return Verdicted("keep", "exempt")
    if s.first_seen is None or (today - s.first_seen).days < MIN_HISTORY_DAYS:
        return Verdicted("keep", "not enough data")
    if s.kind == "screen":
        if s.views < MIN_VIEWS:
            return Verdicted("keep", "not enough data")
        if s.actions == 0:
            return Verdicted("mute", f"{s.views} views, never acted on")
        return Verdicted("keep", "in use")
    if s.runs < MIN_RUNS:
        return Verdicted("keep", "not enough data")
    failing = s.failed_runs >= FAILURE_RATE * s.runs
    fails = f"{s.failed_runs} of {s.runs} runs failed"
    if s.uses == 0:
        if failing:
            return Verdicted("retire", f"no use, {fails}")
        return Verdicted("mute", "no use")
    if s.uses < LOW_USE and failing:
        return Verdicted("mute", f"barely used, {fails}")
    return Verdicted("keep", "in use")


def build_subjects(repo: Repository, today: date) -> list[Subject]:
    since = today - timedelta(days=WINDOW_DAYS - 1)
    calls = repo.mcp_calls_per_source(since)
    runs = repo.run_rollup(since)
    subjects: list[Subject] = []
    for name in sorted(set(calls) | set(runs)):
        r = runs.get(name)
        subjects.append(
            Subject(
                kind="source",
                name=name,
                first_seen=r.first_run if r else None,
                uses=calls.get(name, 0),
                runs=r.runs if r else 0,
                failed_runs=r.failed if r else 0,
                rows_stored=r.records if r else 0,
            )
        )
    views: dict[str, int] = {}
    actions: dict[str, int] = {}
    first: dict[str, date] = {}
    for day, card, kind, count in repo.list_ui_event_rows(since):
        first[card] = min(day, first.get(card, day))
        if kind == "view":
            views[card] = views.get(card, 0) + count
        elif kind in ACTION_KINDS:
            actions[card] = actions.get(card, 0) + count
    for card in sorted(first):
        subjects.append(
            Subject(
                kind="screen",
                name=card,
                first_seen=first[card],
                views=views.get(card, 0),
                actions=actions.get(card, 0),
            )
        )
    return subjects


def build_pruning_review(repo: Repository, today: date) -> dict[str, Any]:
    """One row per source and screen with usage, cost and verdict; retire rows first."""
    order = {"retire": 0, "mute": 1, "keep": 2}
    rows = []
    for s in build_subjects(repo, today):
        v = verdict(s, today)
        row = asdict(s)
        row["first_seen"] = s.first_seen.isoformat() if s.first_seen else None
        row.update(verdict=v.verdict, reason=v.reason)
        rows.append(row)
    rows.sort(key=lambda r: (order[r["verdict"]], r["kind"], r["name"]))
    return {"window_days": WINDOW_DAYS, "as_of": today.isoformat(), "rows": rows}
