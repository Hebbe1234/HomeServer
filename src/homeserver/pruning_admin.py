"""Pruning review on the Admin page: stored one-tap answers, the quarterly snapshot and its job.

An answer (keep, mute or retire) is stored per source or screen; a re-answer replaces it, so a
mute is undone by answering keep. Each answer is also written to the taste ledger as a synthetic
row with a negative issue number (a stable hash of the key), so it can never clash with an issue.
The nightly taste refresh only upserts real issues and leaves those rows alone.
"""

import logging
import zlib
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.pruning import WINDOW_DAYS, build_pruning_review
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.models import PruningAnswerRow, PruningSnapshotRow, TasteDecisionRow
from homeserver.store.repo import Repository
from homeserver.taste import tag_themes

logger = logging.getLogger(__name__)

VERDICTS = ("keep", "mute", "retire")
KINDS = ("source", "screen")
# Taste outcome for each verdict: keep is approval, mute parks, retire rejects.
OUTCOME = {"keep": "approved", "mute": "parked", "retire": "rejected"}


def parse_key(key: str) -> tuple[str, str] | None:
    """`source:weather` or `screen:day` -> (kind, name); None when malformed."""
    kind, _, name = key.partition(":")
    if kind not in KINDS or not name or len(name) > 80:
        return None
    return kind, name


def taste_number(kind: str, name: str) -> int:
    return -(zlib.crc32(f"{kind}:{name}".encode()) + 1)


def record_answer(repo: Repository, kind: str, name: str, verdict: str, now: datetime) -> None:
    """Store (replace) the answer and mirror it into the taste ledger. Caller commits."""
    values = {"verdict": verdict, "answered_at": now}
    repo.session.execute(
        insert(PruningAnswerRow)
        .values(kind=kind, name=name, **values)
        .on_conflict_do_update(index_elements=["kind", "name"], set_=values)
    )
    title = f"Pruning review: {verdict} {kind} {name}"
    taste = {
        "title": title,
        "outcome": OUTCOME[verdict],
        "themes": tag_themes(title, ""),
        "created_at": now,
        "decided_at": now,
        "days_waited": 0,
        "owner_quote": None,
        "refreshed_at": now,
    }
    repo.session.execute(
        insert(TasteDecisionRow)
        .values(issue_number=taste_number(kind, name), **taste)
        .on_conflict_do_update(index_elements=["issue_number"], set_=taste)
    )


def answers(repo: Repository) -> dict[tuple[str, str], PruningAnswerRow]:
    rows = repo.session.scalars(select(PruningAnswerRow))
    return {(r.kind, r.name): r for r in rows}


def muted(repo: Repository) -> set[tuple[str, str]]:
    """What the owner has muted (and not since re-answered); for the Day screen and the review."""
    return {k for k, r in answers(repo).items() if r.verdict == "mute"}


def muted_sources(repo: Repository) -> set[str]:
    """Names of muted sources: collection continues, but notes and reviews leave them out."""
    return {name for kind, name in muted(repo) if kind == "source"}


def latest_snapshot(repo: Repository) -> PruningSnapshotRow | None:
    return repo.session.scalars(
        select(PruningSnapshotRow).order_by(PruningSnapshotRow.taken_at.desc()).limit(1)
    ).first()


def snapshot_due(repo: Repository, snap: PruningSnapshotRow | None) -> bool:
    """Due while a snapshot has a proposed mute/retire row that has no answer since it was taken."""
    if snap is None:
        return False
    given = answers(repo)
    for row in snap.review.get("rows", []):
        if row["verdict"] == "keep":
            continue
        a = given.get((row["kind"], row["name"]))
        if a is None or a.answered_at < snap.taken_at:
            return True
    return False


def admin_view(repo: Repository, now: datetime) -> dict[str, Any]:
    """The live review, one row per source/screen, with the owner's stored answer on each."""
    review = build_pruning_review(repo, now.date())
    given = answers(repo)
    for row in review["rows"]:
        a = given.get((row["kind"], row["name"]))
        row["answer"] = a.verdict if a else None
        row["answered_at"] = a.answered_at.isoformat() if a else None
        row["issue_number"] = a.issue_number if a else None
    snap = latest_snapshot(repo)
    review["snapshot"] = {
        "taken_at": snap.taken_at.isoformat() if snap else None,
        "due": snapshot_due(repo, snap),
    }
    return review


def take_snapshot(repo: Repository, now: datetime, interval_days: int) -> bool:
    """Snapshot the review when none exists or the last is `interval_days` old. Caller commits."""
    snap = latest_snapshot(repo)
    if snap is not None and now - snap.taken_at < timedelta(days=interval_days):
        return False
    repo.session.add(
        PruningSnapshotRow(taken_at=now, review=build_pruning_review(repo, now.date()))
    )
    return True


def make_pruning_job(
    open_repo: OpenRepo, clock: Clock, interval_days: int
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        try:
            with open_repo() as repo:
                if take_snapshot(repo, clock.now(), interval_days):
                    repo.session.commit()
        except Exception:
            logger.exception("pruning review snapshot failed")

    return job


def retire_issue_text(row: dict[str, Any]) -> tuple[str, str]:
    """Title and body of the backlog issue for a retire answer, with the usage/cost evidence."""
    kind, name = row["kind"], row["name"]
    lines = [
        f"The pruning review verdict for {kind} `{name}` is retire (owner answered retire).",
        "",
        f"Reason: {row['reason']}.",
        f"Window: last {WINDOW_DAYS} days, first seen {row['first_seen']}.",
        "",
        "Evidence",
    ]
    if kind == "source":
        lines += [
            f"- MCP calls reading it: {row['uses']}",
            f"- Runs: {row['runs']}, failed: {row['failed_runs']}",
            f"- Rows stored: {row['rows_stored']}",
        ]
    else:
        lines += [f"- Views: {row['views']}", f"- Actions: {row['actions']}"]
    lines += ["", "Remove it and its stored data; collection may already be muted."]
    return f"Retire {kind} {name} (pruning review)", "\n".join(lines)


async def file_retire_issue(
    client: GithubAdminClient, repo: Repository, row: dict[str, Any]
) -> int | None:
    """File the backlog issue for a retire answer once; None when it exists or GitHub failed."""
    answer = repo.session.get(PruningAnswerRow, (row["kind"], row["name"]))
    if answer is None or answer.verdict != "retire" or answer.issue_number is not None:
        return None
    title, body = retire_issue_text(row)
    try:
        created = await client.create_issue(title, body, ["pruning"])
    except GithubAdminError:
        logger.warning("pruning retire issue not filed for %s:%s", row["kind"], row["name"])
        return None
    answer.issue_number = created.number
    try:
        await client.set_board_status(created.number, "todo")
    except GithubAdminError:
        logger.warning("board sync failed for #%s", created.number)
    return created.number
