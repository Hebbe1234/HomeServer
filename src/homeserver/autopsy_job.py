"""Idea autopsy job (#1666): a nightly verdict per shipped epic, 30+ days after it closed.

Reads only counts (`ui_event_daily`, `mcp_call_daily`) and the feature-keys map; one `autopsy`
/ `verdict` record per epic number, overwritten on every run. Nothing is written to GitHub and
no PR or issue text is stored.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.autopsy import (
    WINDOW_DAYS,
    EpicKeys,
    load_feature_keys,
    verdict,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.engagement import ACTION_KINDS
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

SOURCE = "autopsy"
KIND = "verdict"
KEYS_FILE = Path(__file__).resolve().parents[2] / "docs" / "feature-keys.yaml"
RANK = {"keep": 0, "too_early": 1, "unused": 2}


@dataclass(frozen=True)
class KeyVerdict:
    kind: str
    name: str
    label: str
    reason: str


@dataclass(frozen=True)
class EpicVerdict:
    epic: int
    title: str
    closed: date
    label: str  # keep | unused | too_early
    keys: list[KeyVerdict]


def _days_of_data(first: date | None, today: date) -> int:
    if first is None:
        return 0
    return max(0, min(WINDOW_DAYS, (today - first).days + 1))


def _epic_verdict(
    epic: EpicKeys,
    cards: dict[str, tuple[int, int]],
    tools: dict[str, int],
    ui_days: int,
    mcp_days: int,
) -> EpicVerdict:
    results: list[KeyVerdict] = []
    for key in epic.keys:
        if key.kind == "card":
            views, uses = cards.get(key.name, (0, 0))
            v = verdict("card", uses, views, ui_days)
        else:
            v = verdict("mcp_tool", tools.get(key.name, 0), 0, mcp_days)
        results.append(KeyVerdict(key.kind, key.name, v.label, v.reason))
    # One key earning its place keeps the epic; otherwise too_early beats unused.
    label = min((r.label for r in results), key=lambda x: RANK[x])
    return EpicVerdict(epic.epic, epic.title, epic.closed, label, results)


def run_autopsy(repo: Repository, clock: Clock, keys_text: str, timezone: str) -> int:
    """Store a verdict for every epic closed >= 30 days ago; returns how many. Caller commits."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(timezone)).date()
    due = [e for e in load_feature_keys(keys_text) if (today - e.closed).days >= WINDOW_DAYS]
    if not due:
        return 0
    since = today - timedelta(days=WINDOW_DAYS - 1)
    cards: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for day, card, kind, count in repo.list_ui_event_rows(since):
        if day > today:
            continue
        if kind == "view":
            cards[card][0] += count
        elif kind in ACTION_KINDS:
            cards[card][1] += count
    tools: dict[str, int] = defaultdict(int)
    for row in repo.list_mcp_daily(since):
        if row.day <= today:
            tools[row.tool] += row.calls
    ui_days = _days_of_data(repo.first_ui_event_day(), today)
    mcp_days = _days_of_data(repo.first_mcp_daily_day(), today)
    card_counts = {k: (v[0], v[1]) for k, v in cards.items()}
    for epic in due:
        result = _epic_verdict(epic, card_counts, tools, ui_days, mcp_days)
        repo.upsert_record(
            Record(
                SOURCE,
                KIND,
                str(epic.epic),
                {
                    "epic": result.epic,
                    "title": result.title,
                    "closed": result.closed.isoformat(),
                    "label": result.label,
                    "keys": [vars(k) for k in result.keys],
                },
                now,
            )
        )
    return len(due)


def load_verdicts(repo: Repository) -> list[EpicVerdict]:
    out = []
    for r in repo.list_records(SOURCE, KIND):
        p = r.payload
        out.append(
            EpicVerdict(
                epic=int(p["epic"]),
                title=str(p["title"]),
                closed=date.fromisoformat(str(p["closed"])),
                label=str(p["label"]),
                keys=[KeyVerdict(**k) for k in p["keys"]],
            )
        )
    return sorted(out, key=lambda v: v.epic)


def make_autopsy_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            run_autopsy(repo, clock, KEYS_FILE.read_text(), settings.timezone)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("idea autopsy failed")

    return job
