"""Errata: notes log the soft claims they make so they can be graded against what happened."""

import logging
from datetime import date, datetime
from typing import Any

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
