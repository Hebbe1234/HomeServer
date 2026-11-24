from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from homeserver.sources.base import Record, SourceStatus
from homeserver.store.models import OAuthTokenRow, RecordRow, SourceStatusRow


@dataclass(frozen=True)
class OAuthToken:
    """A stored OAuth refresh token; the secret is kept out of repr so logs cannot leak it."""

    provider: str
    refresh_token: str = field(repr=False)
    scope: str
    updated_at: datetime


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

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        """Records of a source and kind, oldest first; `since` is an inclusive lower bound."""
        stmt = select(RecordRow).where(RecordRow.source == source, RecordRow.kind == kind)
        if since is not None:
            stmt = stmt.where(RecordRow.observed_at >= since)
        rows = self._session.scalars(stmt.order_by(RecordRow.observed_at, RecordRow.id))
        return [Record(r.source, r.kind, r.external_id, r.payload, r.observed_at) for r in rows]

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        """Records of a source and kind observed in [start, end), oldest first."""
        rows = self._session.scalars(
            select(RecordRow)
            .where(
                RecordRow.source == source,
                RecordRow.kind == kind,
                RecordRow.observed_at >= start,
                RecordRow.observed_at < end,
            )
            .order_by(RecordRow.observed_at, RecordRow.id)
        )
        return [Record(r.source, r.kind, r.external_id, r.payload, r.observed_at) for r in rows]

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

    def get_oauth_token(self, provider: str) -> OAuthToken | None:
        row = self._session.get(OAuthTokenRow, provider)
        if row is None:
            return None
        return OAuthToken(row.provider, row.refresh_token, row.scope, row.updated_at)

    def set_oauth_token(self, provider: str, refresh_token: str, scope: str, at: datetime) -> None:
        stmt = insert(OAuthTokenRow).values(
            provider=provider, refresh_token=refresh_token, scope=scope, updated_at=at
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["provider"],
            set_={"refresh_token": refresh_token, "scope": scope, "updated_at": at},
        )
        self._session.execute(stmt)

    def ping(self) -> bool:
        try:
            self._session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return False
        return True

    def database_size(self) -> int:
        return int(
            self._session.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
        )
