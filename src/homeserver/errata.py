"""Errata: notes log the soft claims they make so they can be graded against what happened."""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from homeserver.store.models import ClaimRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


def record_claim(
    session: Session,
    kind: str,
    subject_date: date,
    value: dict[str, Any],
    grader_key: str,
    made_at: datetime,
) -> bool:
    """Store a claim; True if new. One claim per kind, subject date and grader (first one wins)."""
    result = session.execute(
        insert(ClaimRow)
        .values(
            kind=kind,
            made_at=made_at,
            subject_date=subject_date,
            value=value,
            grader_key=grader_key,
        )
        .on_conflict_do_nothing(constraint="uq_claim_kind_date_grader")
        .returning(ClaimRow.id)
    )
    return result.scalar_one_or_none() is not None


def note_claim(
    repo: Repository,
    kind: str,
    subject_date: date,
    value: dict[str, Any],
    grader_key: str,
    made_at: datetime,
) -> None:
    """Record and commit a claim from a note builder; never lets a failure reach the note."""
    try:
        with repo.session.begin_nested():
            record_claim(repo.session, kind, subject_date, value, grader_key, made_at)
        repo.session.commit()
    except Exception:
        logger.warning("errata: recording %s claim failed", kind, exc_info=True)


HIT_RATE_DAYS = 28
WRONG_DAYS = 7
MIN_GRADED = 10  # graded claims a kind needs before its hit rate counts for anything
LABELS = {
    "commute_verdict": "commute",
    "sky_tonight": "sky",
    "cheapest_hours": "cheap hours",
}
LINE_EXAMPLES = 2


@dataclass(frozen=True)
class KindRate:
    kind: str
    hits: int
    misses: int
    graded: int  # hits + misses; ungradable claims are left out
    hit_rate: float | None  # None while there is nothing graded


@dataclass(frozen=True)
class WrongClaim:
    kind: str
    subject_date: date
    detail: str


@dataclass(frozen=True)
class Errata:
    kinds: list[KindRate]
    wrong: list[WrongClaim]


def hit_rates(repo: Repository, today: date, days: int = HIT_RATE_DAYS) -> list[KindRate]:
    """Per kind: hits and misses among claims whose subject date lies in the last `days` days."""
    since = today - timedelta(days=days)
    rows = repo.session.execute(
        select(ClaimRow.kind, ClaimRow.outcome, func.count())
        .where(ClaimRow.subject_date > since, ClaimRow.outcome.in_(("hit", "miss")))
        .group_by(ClaimRow.kind, ClaimRow.outcome)
    ).all()
    counts: dict[str, dict[str, int]] = {}
    for kind, outcome, n in rows:
        counts.setdefault(kind, {})[str(outcome)] = n
    out = []
    for kind in sorted(counts):
        hits, misses = counts[kind].get("hit", 0), counts[kind].get("miss", 0)
        out.append(KindRate(kind, hits, misses, hits + misses, hits / (hits + misses)))
    return out


def wrong_claims(repo: Repository, first: date, last: date) -> list[WrongClaim]:
    """Claims graded a miss whose subject date lies in [first, last], oldest first."""
    rows = repo.session.scalars(
        select(ClaimRow)
        .where(
            ClaimRow.outcome == "miss",
            ClaimRow.subject_date >= first,
            ClaimRow.subject_date <= last,
        )
        .order_by(ClaimRow.subject_date, ClaimRow.id)
    )
    return [WrongClaim(r.kind, r.subject_date, r.detail or "") for r in rows]


def get_errata(repo: Repository, today: date) -> Errata:
    """Hit rate per kind over 28 days and the wrong claims of the last 7 days."""
    return Errata(
        hit_rates(repo, today),
        wrong_claims(repo, today - timedelta(days=WRONG_DAYS), today),
    )


def errata_line(wrong: list[WrongClaim]) -> str | None:
    """'3 claims wrong this week: sky: claimed 10 % cloud, actual 80 %'; None when none."""
    if not wrong:
        return None
    noun = "claim" if len(wrong) == 1 else "claims"
    shown = [
        f"{LABELS.get(w.kind, w.kind)}: {w.detail}".rstrip(": ") for w in wrong[-LINE_EXAMPLES:]
    ]
    return f"{len(wrong)} {noun} wrong this week: " + "; ".join(shown)


def review_errata_line(repo: Repository, week_start: date) -> str | None:
    """The weekly review line for the Monday-Sunday week starting `week_start`."""
    return errata_line(wrong_claims(repo, week_start, week_start + timedelta(days=6)))


def card_hit_rates(repo: Repository, today: date) -> dict[str, float]:
    """Hit rate per Day-screen card id, only for kinds with at least MIN_GRADED graded claims."""
    by_kind = {r.kind: r for r in hit_rates(repo, today)}
    out: dict[str, float] = {}
    for card, kind in CARD_KINDS.items():
        rate = by_kind.get(kind)
        if rate is not None and rate.hit_rate is not None and rate.graded >= MIN_GRADED:
            out[card] = rate.hit_rate
    return out


CARD_KINDS = {"commute": "commute_verdict", "sky": "sky_tonight", "price": "cheapest_hours"}
