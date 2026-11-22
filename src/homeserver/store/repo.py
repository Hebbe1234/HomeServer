from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from homeserver.sources.base import Record, SourceStatus
from homeserver.store.models import RecordRow, SourceStatusRow


class Repository:
    def __init__(self, session: Session) -> None:
        self._session = session

    @property
    def session(self) -> Session:
        """The underlying session; the caller owns commit/rollback."""
        return self._session

    def upsert_record(self, r: Record) -> None:
        stmt = insert(RecordRow).values(
            source=r.source,
            kind=r.kind,
            external_id=r.external_id,
            payload=r.payload,
            observed_at=r.observed_at,
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_records_key",
            set_={"payload": stmt.excluded.payload, "observed_at": stmt.excluded.observed_at},
        )
        self._session.execute(stmt)

    def latest_record(self, source: str, kind: str) -> Record | None:
        row = self._session.scalars(
            select(RecordRow)
            .where(RecordRow.source == source, RecordRow.kind == kind)
            .order_by(RecordRow.observed_at.desc(), RecordRow.id.desc())
            .limit(1)
        ).first()
        if row is None:
            return None
        return Record(row.source, row.kind, row.external_id, row.payload, row.observed_at)

    def mark_success(self, source: str, at: datetime) -> None:
        stmt = insert(SourceStatusRow).values(
            source=source, last_success=at, last_error=None, last_attempt=at
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["source"],
            set_={"last_success": at, "last_error": None, "last_attempt": at},
        )
        self._session.execute(stmt)

    def mark_error(self, source: str, at: datetime, error: str) -> None:
        stmt = insert(SourceStatusRow).values(source=source, last_error=error, last_attempt=at)
        stmt = stmt.on_conflict_do_update(
            index_elements=["source"],
            set_={"last_error": error, "last_attempt": at},
        )
        self._session.execute(stmt)

    def get_status(self, source: str) -> SourceStatus | None:
        row = self._session.get(SourceStatusRow, source)
        if row is None:
            return None
        return SourceStatus(row.source, row.last_success, row.last_error, row.last_attempt)

    def ping(self) -> bool:
        try:
            self._session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return False
        return True
