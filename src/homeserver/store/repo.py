import calendar
import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from homeserver.almanac import AlmanacStatus, Dismissal
from homeserver.cooling_off import OUTCOMES, answer_update, decide_on, validate_item
from homeserver.dead_series import ANSWERS as SERIES_ANSWERS
from homeserver.dead_series import SILENCE_DAYS as SERIES_SILENCE_DAYS
from homeserver.retyped import Pattern
from homeserver.sources.base import Record, SourceStatus
from homeserver.store.models import (
    AdminAuditRow,
    AgentShipEventRow,
    AlmanacDismissalRow,
    AlmanacStatusRow,
    ApiTokenRow,
    ArchiveItemRow,
    AuthEventRow,
    AuthSessionRow,
    CaptureRow,
    CirclePersonRow,
    ClimateDailyRow,
    ContrarianPickRow,
    CoolingItemRow,
    FactConfirmationRow,
    FieldFillRow,
    FreshStartOfferRow,
    GapReadFeedbackRow,
    GiftIdeaRow,
    GoalEntryRow,
    GoalRow,
    McpCallDailyRow,
    McpCallRow,
    McpPairRow,
    MediaMarkRow,
    NetworkDeviceLabelRow,
    NewsDismissalRow,
    NoteRow,
    OAuthTokenRow,
    PapercutClusterRow,
    PapercutRow,
    ParcelRow,
    PersonRow,
    PlaceRow,
    PurchaseVerdictRow,
    RecordRow,
    RetypedPatternRow,
    RetypedScanRow,
    RhythmMuteRow,
    SearchIndexRow,
    SeriesAnswerRow,
    ShelfTrimDecisionRow,
    ShipSampleRow,
    SourceRunRow,
    SourceStatusRow,
    TasteDecisionRow,
    TripBookingRow,
    TripPackItemRow,
    TripRow,
    TripwireRow,
    TripwireSampleRow,
    UiCardRetiredRow,
    UiEventDailyRow,
    UiLayoutRow,
    WelfareStateRow,
    WhatsOnRunStatRow,
    WishEventRow,
)

logger = logging.getLogger(__name__)

GAP_SKIP_DAYS = 30  # a skipped gap-read article stays hidden this long
RECOVERY_SOURCE = "hub"  # records written by the hub itself, not fetched from a source
RECOVERY_KIND = "source_recovered"


@dataclass(frozen=True)
class SearchDoc:
    """One searchable thing, as a projection hands it to the search index."""

    ref: str  # unique within its source
    title: str
    body: str = ""
    day: date | None = None
    url_hint: str | None = None


@dataclass(frozen=True)
class Tripwire:
    id: int
    text: str
    source: str
    predicate: dict[str, Any]
    created_at: datetime
    fired_at: datetime | None
    rearm: bool
    cancelled_at: datetime | None
    fired_value: float | None = None
    shown_at: datetime | None = None


@dataclass(frozen=True)
class NoteMeta:
    """An indexed Obsidian note without its text (the text stays in the vault)."""

    path: str
    title: str
    tags: list[str]
    links: list[str]
    mtime: datetime


@dataclass(frozen=True)
class Parcel:
    id: int
    tracking_number: str
    carrier: str | None
    label: str
    status: str
    status_text: str | None
    eta: datetime | None
    last_event_at: datetime | None
    delivered_at: datetime | None
    archived: bool
    created_at: datetime


def _parcel(row: ParcelRow) -> Parcel:
    return Parcel(
        id=row.id,
        tracking_number=row.tracking_number,
        carrier=row.carrier,
        label=row.label,
        status=row.status,
        status_text=row.status_text,
        eta=row.eta,
        last_event_at=row.last_event_at,
        delivered_at=row.delivered_at,
        archived=row.archived,
        created_at=row.created_at,
    )


PARCEL_EDITABLE = ("label", "carrier", "archived")


def _tripwire(row: TripwireRow) -> Tripwire:
    return Tripwire(
        id=row.id,
        text=row.text,
        source=row.source,
        predicate=dict(row.predicate),
        created_at=row.created_at,
        fired_at=row.fired_at,
        rearm=row.rearm,
        cancelled_at=row.cancelled_at,
        fired_value=row.fired_value,
        shown_at=row.shown_at,
    )


RETYPED_STATUSES = ("new", "accepted", "dismissed")


@dataclass(frozen=True)
class RetypedPattern:
    id: int
    fingerprint: str
    count: int
    first_seen: datetime
    last_seen: datetime
    quotes: list[str]
    status: str
    draft_text: str | None
    updated_at: datetime


def _retyped(row: RetypedPatternRow) -> RetypedPattern:
    return RetypedPattern(
        id=row.id,
        fingerprint=row.fingerprint,
        count=row.count,
        first_seen=row.first_seen,
        last_seen=row.last_seen,
        quotes=list(row.quotes),
        status=row.status,
        draft_text=row.draft_text,
        updated_at=row.updated_at,
    )


@dataclass(frozen=True)
class Papercut:
    id: int
    text: str | None
    screen: str | None
    card: str | None
    device_kind: str | None
    build_version: str | None
    events: list[dict[str, Any]]
    created_at: datetime
    dismissed_at: datetime | None
    issue_number: int | None = None
    filed_at: datetime | None = None


def _papercut(row: PapercutRow) -> Papercut:
    return Papercut(
        id=row.id,
        text=row.text,
        screen=row.screen,
        card=row.card,
        device_kind=row.device_kind,
        build_version=row.build_version,
        events=list(row.events),
        created_at=row.created_at,
        dismissed_at=row.dismissed_at,
        issue_number=row.issue_number,
        filed_at=row.filed_at,
    )


@dataclass(frozen=True)
class OAuthToken:
    """A stored OAuth refresh token; the secret is kept out of repr so logs cannot leak it."""

    provider: str
    refresh_token: str = field(repr=False)
    scope: str
    updated_at: datetime


@dataclass(frozen=True)
class ApiToken:
    """A machine token's metadata; the hash is kept out of repr so logs cannot leak it."""

    id: str
    name: str
    scope: str
    secret_hash: str = field(repr=False)
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True)
class AuthSession:
    id: str = field(repr=False)  # the hash of the cookie value; kept out of logs anyway
    subject: str
    email: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


def _auth_session(row: AuthSessionRow) -> AuthSession:
    return AuthSession(
        row.id,
        row.subject,
        row.email,
        row.created_at,
        row.last_seen_at,
        row.expires_at,
        row.revoked_at,
    )


def _api_token(row: ApiTokenRow) -> ApiToken:
    return ApiToken(
        row.id,
        row.name,
        row.scope,
        row.secret_hash,
        row.created_at,
        row.expires_at,
        row.last_used_at,
        row.revoked_at,
    )


@dataclass(frozen=True)
class ArchiveItem:
    bookmark_id: int
    url: str
    status: str
    path: str | None
    bytes: int | None
    fetched_at: datetime | None
    error: str | None


@dataclass(frozen=True)
class RunRollup:
    runs: int
    failed: int
    records: int
    first_run: date


@dataclass(frozen=True)
class Person:
    id: int
    name: str
    birth_month: int
    birth_day: int
    birth_year: int | None
    notes: str | None
    created_at: datetime


@dataclass(frozen=True)
class GiftIdea:
    id: int
    person_id: int
    text: str
    created_at: datetime
    done: bool


@dataclass(frozen=True)
class Trip:
    id: int
    name: str
    destination: str
    lat: float | None
    lon: float | None
    geo_state: str | None  # "found", "not_found" (geocoder had no match) or None (not tried)
    start_date: date
    end_date: date
    note: str | None
    created_at: datetime


@dataclass(frozen=True)
class TripBooking:
    id: int
    trip_id: int
    kind: str
    title: str
    reference: str | None
    starts_at: datetime | None
    note: str | None


@dataclass(frozen=True)
class TripPackItem:
    id: int
    trip_id: int
    text: str
    packed: bool
    position: int


@dataclass(frozen=True)
class Goal:
    id: int
    name: str
    metric: str
    target: float
    unit: str | None
    period_start: date
    period_end: date
    created_at: datetime
    archived: bool


@dataclass(frozen=True)
class GoalEntry:
    id: int
    goal_id: int
    amount: float
    entry_date: date
    note: str | None


# Known goal metrics; `manual` goals are fed by entries, the others are computed from stored data.
GOAL_METRICS = ("manual", "films_watched", "library_loans")


_UNSET: Any = object()
_LEAP_YEAR = 2000  # a leap year, so 29 Feb is valid when no birth year is known


@dataclass(frozen=True)
class FreshStartOffer:
    id: int
    item_kind: str
    item_id: str
    item_name: str
    days: int
    restart_target: float
    landmark_kind: str
    landmark_date: date
    landmark_label: str
    status: str
    created_at: datetime
    resolved_at: datetime | None


def _fresh_start_offer(row: FreshStartOfferRow) -> FreshStartOffer:
    return FreshStartOffer(
        row.id,
        row.item_kind,
        row.item_id,
        row.item_name,
        row.days,
        row.restart_target,
        row.landmark_kind,
        row.landmark_date,
        row.landmark_label,
        row.status,
        row.created_at,
        row.resolved_at,
    )


@dataclass(frozen=True)
class CirclePerson:
    id: int
    name: str
    aliases: tuple[str, ...]
    muted: bool
    target_gap_days: int | None
    birthday_id: int | None


def _circle(row: CirclePersonRow) -> CirclePerson:
    return CirclePerson(
        row.id, row.name, tuple(row.aliases), row.muted, row.target_gap_days, row.birthday_id
    )


def _clean_aliases(aliases: Sequence[str]) -> list[str]:
    seen: dict[str, str] = {}
    for a in aliases:
        a = a.strip()
        if a:
            seen.setdefault(a.casefold(), a)
    return list(seen.values())


def _check_gap(days: int | None) -> None:
    if days is not None and not 1 <= days <= 3650:
        raise ValueError("target gap must be 1-3650 days")


@dataclass(frozen=True)
class DeviceLabel:
    mac: str
    name: str | None
    known: bool
    updated_at: datetime


def _validate_birthday(month: int, day: int, year: int | None) -> None:
    if not 1 <= month <= 12:
        raise ValueError(f"birth month must be 1-12, got {month}")
    check_year = _LEAP_YEAR if year is None else year
    if not 1 <= day <= calendar.monthrange(check_year, month)[1]:
        raise ValueError(f"invalid birth date: month {month}, day {day}, year {year}")


def _person(row: PersonRow) -> Person:
    return Person(
        row.id, row.name, row.birth_month, row.birth_day, row.birth_year, row.notes, row.created_at
    )


@dataclass(frozen=True)
class CoolingItem:
    id: int
    name: str
    price_dkk: int
    link: str | None
    added_at: datetime
    decide_on: date
    outcome: str | None
    decided_at: datetime | None
    snoozed_count: int


def _cooling(row: CoolingItemRow) -> CoolingItem:
    return CoolingItem(
        row.id,
        row.name,
        row.price_dkk,
        row.link,
        row.added_at,
        row.decide_on,
        row.outcome,
        row.decided_at,
        row.snoozed_count,
    )


def _trip(row: TripRow) -> Trip:
    return Trip(
        row.id,
        row.name,
        row.destination,
        row.lat,
        row.lon,
        row.geo_state,
        row.start_date,
        row.end_date,
        row.note,
        row.created_at,
    )


def _trip_booking(row: TripBookingRow) -> TripBooking:
    return TripBooking(
        row.id, row.trip_id, row.kind, row.title, row.reference, row.starts_at, row.note
    )


def _trip_pack_item(row: TripPackItemRow) -> TripPackItem:
    return TripPackItem(row.id, row.trip_id, row.text, row.packed, row.position)


def _gift(row: GiftIdeaRow) -> GiftIdea:
    return GiftIdea(row.id, row.person_id, row.text, row.created_at, row.done)


def _goal(row: GoalRow) -> Goal:
    return Goal(
        row.id,
        row.name,
        row.metric,
        row.target,
        row.unit,
        row.period_start,
        row.period_end,
        row.created_at,
        row.archived,
    )


def _goal_entry(row: GoalEntryRow) -> GoalEntry:
    return GoalEntry(row.id, row.goal_id, row.amount, row.entry_date, row.note)


@dataclass(frozen=True)
class AuditEntry:
    id: int
    at: datetime
    actor: str
    action: str
    issue_number: int
    previous_labels: list[str]
    previous_state: str
    undone_at: datetime | None


# Actions that `POST /admin/undo` can revert (labels restored; reject and cancel reopen).
UNDOABLE_ACTIONS = ("auto-breakdown", "approve", "reject", "park", "edit", "cancel")


def _audit(row: AdminAuditRow) -> AuditEntry:
    return AuditEntry(
        row.id,
        row.at,
        row.actor,
        row.action,
        row.issue_number,
        list(row.previous_labels),
        row.previous_state,
        row.undone_at,
    )


@dataclass(frozen=True)
class SlowDrive:
    observed_at: datetime
    direction: str
    minutes_lost: float
    cause_kind: str  # event, weather, day_kind or none
    cause_label: str
    venue: str | None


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
            first_seen_at=r.observed_at,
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

    def list_records_before(self, source: str, kind: str, before: datetime) -> list[Record]:
        """Records of a source and kind observed before `before`, oldest first."""
        rows = self._session.scalars(
            select(RecordRow)
            .where(
                RecordRow.source == source, RecordRow.kind == kind, RecordRow.observed_at < before
            )
            .order_by(RecordRow.observed_at, RecordRow.id)
        )
        return [Record(r.source, r.kind, r.external_id, r.payload, r.observed_at) for r in rows]

    def delete_records_except(self, source: str, kind: str, keep: set[str]) -> None:
        self.session.execute(
            delete(RecordRow).where(
                RecordRow.source == source,
                RecordRow.kind == kind,
                RecordRow.external_id.not_in(keep),
            )
        )

    def delete_records_before(self, source: str, kind: str, before: datetime) -> int:
        """Delete the records of a source and kind observed before `before`."""
        result = self._session.execute(
            delete(RecordRow).where(
                RecordRow.source == source,
                RecordRow.kind == kind,
                RecordRow.observed_at < before,
            )
        )
        return int(getattr(result, "rowcount", 0) or 0)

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

    def list_slow_drives(self, since: datetime) -> list[SlowDrive]:
        """Explained slow drives observed at or after `since`, oldest first."""
        out = []
        for r in self.list_records("commute", "slow_drive", since=since):
            p = r.payload
            out.append(
                SlowDrive(
                    observed_at=r.observed_at,
                    direction=str(p["direction"]),
                    minutes_lost=float(p["minutes_lost"]),
                    cause_kind=str(p["cause_kind"]),
                    cause_label=str(p["cause_label"]),
                    venue=str(p["venue"]) if p.get("venue") else None,
                )
            )
        return out

    def mark_success(self, source: str, at: datetime) -> None:
        before = self._session.get(SourceStatusRow, source)
        if before is not None and before.last_error is not None:
            # The source was failing and works again: keep a trace, since status only has "now".
            failed_at = before.last_attempt or at
            self.upsert_record(
                Record(
                    RECOVERY_SOURCE,
                    RECOVERY_KIND,
                    f"{source}:{at.isoformat()}",
                    {
                        "source": source,
                        "failed_at": failed_at.isoformat(),
                        "recovered_at": at.isoformat(),
                        "error": before.last_error,
                    },
                    at,
                )
            )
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

    def add_run(
        self,
        source: str,
        started_at: datetime,
        ok: bool,
        records: int,
        error: str | None,
        backfill: bool = False,
    ) -> None:
        """Log one run. Never breaks the caller's transaction: the insert runs in a savepoint
        and a failure is swallowed."""
        try:
            with self._session.begin_nested():
                self._session.add(
                    SourceRunRow(
                        source=source,
                        started_at=started_at,
                        ok=ok,
                        records=records,
                        error=error,
                        backfill=backfill,
                    )
                )
        except SQLAlchemyError:
            logger.exception("could not log run of source %s", source)

    def list_field_fill(self, since: date) -> list[FieldFillRow]:
        """Field fill rows from day `since` on (quiet failure sentinel)."""
        return list(self._session.scalars(select(FieldFillRow).where(FieldFillRow.day >= since)))

    def list_runs(self, source: str, since: datetime) -> list[SourceRunRow]:
        """Runs of `source` started at or after `since`, oldest first, plus the very first run
        ever logged (so coverage knows when the log begins)."""
        first = self._session.scalar(
            select(SourceRunRow)
            .where(SourceRunRow.source == source)
            .order_by(SourceRunRow.started_at)
            .limit(1)
        )
        rows = list(
            self._session.scalars(
                select(SourceRunRow)
                .where(SourceRunRow.source == source, SourceRunRow.started_at >= since)
                .order_by(SourceRunRow.started_at)
            )
        )
        if first is not None and (not rows or rows[0].id != first.id) and first.started_at < since:
            rows.insert(0, first)
        return rows

    def prune_runs(self, before: datetime) -> int:
        result = self._session.execute(delete(SourceRunRow).where(SourceRunRow.started_at < before))
        return int(getattr(result, "rowcount", 0) or 0)

    def list_statuses(self) -> list[SourceStatus]:
        rows = self._session.scalars(select(SourceStatusRow).order_by(SourceStatusRow.source))
        return [SourceStatus(r.source, r.last_success, r.last_error, r.last_attempt) for r in rows]

    def count_records_by_kind(
        self, since: datetime, until: datetime, exclude_sources: Collection[str] = ()
    ) -> list[tuple[str, str, int]]:
        """(source, kind, count) of records first stored in (since, until], sorted."""
        stmt = (
            select(RecordRow.source, RecordRow.kind, func.count())
            .where(RecordRow.first_seen_at > since, RecordRow.first_seen_at <= until)
            .group_by(RecordRow.source, RecordRow.kind)
            .order_by(RecordRow.source, RecordRow.kind)
        )
        if exclude_sources:
            stmt = stmt.where(RecordRow.source.not_in(list(exclude_sources)))
        return [(s, k, int(n)) for s, k, n in self._session.execute(stmt)]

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

    def add_person(
        self,
        name: str,
        birth_month: int,
        birth_day: int,
        birth_year: int | None,
        notes: str | None,
        at: datetime,
    ) -> Person:
        name = name.strip()
        if not name:
            raise ValueError("name must not be empty")
        _validate_birthday(birth_month, birth_day, birth_year)
        row = PersonRow(
            name=name,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_year=birth_year,
            notes=notes,
            created_at=at,
        )
        self._session.add(row)
        self._session.flush()
        return _person(row)

    def list_people(self) -> list[Person]:
        rows = self._session.scalars(select(PersonRow).order_by(PersonRow.id))
        return [_person(r) for r in rows]

    def update_person(
        self,
        person_id: int,
        *,
        name: str = _UNSET,
        birth_month: int = _UNSET,
        birth_day: int = _UNSET,
        birth_year: int | None = _UNSET,
        notes: str | None = _UNSET,
    ) -> Person | None:
        """Change the given fields only (pass None to clear birth_year or notes)."""
        row = self._session.get(PersonRow, person_id)
        if row is None:
            return None
        new_name = row.name if name is _UNSET else name.strip()
        if not new_name:
            raise ValueError("name must not be empty")
        month = row.birth_month if birth_month is _UNSET else birth_month
        day = row.birth_day if birth_day is _UNSET else birth_day
        year = row.birth_year if birth_year is _UNSET else birth_year
        _validate_birthday(month, day, year)
        row.name, row.birth_month, row.birth_day, row.birth_year = new_name, month, day, year
        if notes is not _UNSET:
            row.notes = notes
        self._session.flush()
        return _person(row)

    def delete_person(self, person_id: int) -> bool:
        """Delete a person and, via the foreign key, their gift ideas."""
        result = self._session.execute(delete(PersonRow).where(PersonRow.id == person_id))
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def news_dismissed_ids(self, since: datetime) -> set[str]:
        """Ids of breaking-news items dismissed at or after `since`."""
        stmt = select(NewsDismissalRow.item_id).where(NewsDismissalRow.dismissed_at >= since)
        return set(self._session.scalars(stmt))

    def dismiss_news(self, item_id: str, at: datetime, keep_since: datetime) -> None:
        """Remember a dismissal (a repeat keeps the first time); drop those before `keep_since`."""
        self._session.execute(
            delete(NewsDismissalRow).where(NewsDismissalRow.dismissed_at < keep_since)
        )
        if self._session.get(NewsDismissalRow, item_id) is None:
            self._session.add(NewsDismissalRow(item_id=item_id, dismissed_at=at))
        self._session.flush()

    def list_almanac_dismissals(self) -> list[Dismissal]:
        rows = self._session.scalars(select(AlmanacDismissalRow))
        return [Dismissal(r.entry_key, r.year, r.dismissed, r.snoozed_until) for r in rows]

    def set_almanac_dismissal(
        self, entry_key: str, year: int, *, dismissed: bool, snoozed_until: date | None
    ) -> Dismissal:
        """Upsert the answer for (entry, year); a later answer replaces the earlier one."""
        row = self._session.get(AlmanacDismissalRow, (entry_key, year))
        if row is None:
            row = AlmanacDismissalRow(entry_key=entry_key, year=year)
            self._session.add(row)
        row.dismissed = dismissed
        row.snoozed_until = snoozed_until
        self._session.flush()
        return Dismissal(row.entry_key, row.year, row.dismissed, row.snoozed_until)

    def list_almanac_status(self) -> list[AlmanacStatus]:
        rows = self._session.scalars(select(AlmanacStatusRow).order_by(AlmanacStatusRow.entry_key))
        return [
            AlmanacStatus(r.entry_key, r.next_date, r.verified_on, r.task_id, r.task_for)
            for r in rows
        ]

    def upsert_almanac_status(self, entry_key: str, next_date: date, verified_on: date) -> None:
        """Record the entry's next date and verification day, keeping any task already made."""
        row = self._session.get(AlmanacStatusRow, entry_key)
        if row is None:
            row = AlmanacStatusRow(entry_key=entry_key)
            self._session.add(row)
        row.next_date = next_date
        row.verified_on = verified_on
        self._session.flush()

    def set_almanac_task(self, entry_key: str, task_id: str, task_for: date) -> None:
        row = self._session.get(AlmanacStatusRow, entry_key)
        if row is None:
            raise KeyError(entry_key)
        row.task_id = task_id
        row.task_for = task_for
        self._session.flush()

    def add_cooling_item(
        self, name: str, price_dkk: int, link: str | None, at: datetime, days: int
    ) -> CoolingItem:
        """Park an item until `at` + `days`; raises ValueError on invalid input."""
        name, price_dkk, link = validate_item(name, price_dkk, link)
        row = CoolingItemRow(
            name=name,
            price_dkk=price_dkk,
            link=link,
            added_at=at,
            decide_on=decide_on(at.date(), days),
            snoozed_count=0,
        )
        self._session.add(row)
        self._session.flush()
        return _cooling(row)

    def list_cooling_items(self) -> list[CoolingItem]:
        """All items, oldest decision day first (id breaks ties)."""
        rows = self._session.scalars(
            select(CoolingItemRow).order_by(CoolingItemRow.decide_on, CoolingItemRow.id)
        )
        return [_cooling(r) for r in rows]

    def set_cooling_outcome(self, item_id: int, outcome: str, at: datetime) -> bool:
        """Record buy/drop on an open item; False when unknown or already decided."""
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {', '.join(OUTCOMES)}")
        row = self._session.get(CoolingItemRow, item_id)
        if row is None or row.outcome is not None:
            return False
        row.outcome = outcome
        row.decided_at = at
        self._session.flush()
        return True

    def answer_cooling_item(
        self, item_id: int, answer: str, at: datetime, days: int
    ) -> CoolingItem | None:
        """Apply buy / drop / wait; None when unknown. Raises AlreadyDecided / ValueError."""
        row = self._session.get(CoolingItemRow, item_id)
        if row is None:
            return None
        changes = answer_update(row.outcome, answer, at.date(), days, row.snoozed_count)
        for key, value in changes.items():
            setattr(row, key, value)
        if "outcome" in changes:
            row.decided_at = at
        self._session.flush()
        return _cooling(row)

    def cooling_saved(self, start: datetime | None = None, end: datetime | None = None) -> int:
        """Sum of the prices of dropped items, optionally decided in [start, end)."""
        stmt = select(func.coalesce(func.sum(CoolingItemRow.price_dkk), 0)).where(
            CoolingItemRow.outcome == "drop"
        )
        if start is not None:
            stmt = stmt.where(CoolingItemRow.decided_at >= start)
        if end is not None:
            stmt = stmt.where(CoolingItemRow.decided_at < end)
        return int(self._session.scalar(stmt) or 0)

    def upsert_climate_days(self, rows: Sequence[tuple[date, float | None, float | None]]) -> None:
        """Insert or replace climate_daily rows (day, mean temperature, precipitation sum)."""
        for i in range(0, len(rows), 5000):  # stay far below the bind-parameter limit
            stmt = insert(ClimateDailyRow).values(
                [{"day": d, "temp_mean": t, "precip_sum": p} for d, t, p in rows[i : i + 5000]]
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["day"],
                set_={"temp_mean": stmt.excluded.temp_mean, "precip_sum": stmt.excluded.precip_sum},
            )
            self._session.execute(stmt)

    def climate_coverage(self) -> tuple[date, date] | None:
        """First and last stored climate day, or None when the table is empty."""
        first, last = self._session.execute(
            select(func.min(ClimateDailyRow.day), func.max(ClimateDailyRow.day))
        ).one()
        return None if first is None else (first, last)

    def list_climate_days(
        self, start: date, end: date
    ) -> list[tuple[date, float | None, float | None]]:
        """Climate days from `start` to `end` inclusive, oldest first."""
        rows = self._session.scalars(
            select(ClimateDailyRow)
            .where(ClimateDailyRow.day >= start, ClimateDailyRow.day <= end)
            .order_by(ClimateDailyRow.day)
        )
        return [(r.day, r.temp_mean, r.precip_sum) for r in rows]

    def add_gift_idea(self, person_id: int, text: str, at: datetime) -> GiftIdea:
        text = text.strip()
        if not text:
            raise ValueError("gift idea text must not be empty")
        if self._session.get(PersonRow, person_id) is None:
            raise ValueError(f"no person with id {person_id}")
        row = GiftIdeaRow(person_id=person_id, text=text, created_at=at, done=False)
        self._session.add(row)
        self._session.flush()
        return _gift(row)

    def list_gift_ideas(self, person_id: int) -> list[GiftIdea]:
        rows = self._session.scalars(
            select(GiftIdeaRow).where(GiftIdeaRow.person_id == person_id).order_by(GiftIdeaRow.id)
        )
        return [_gift(r) for r in rows]

    def delete_gift_idea(self, gift_idea_id: int) -> bool:
        result = self._session.execute(delete(GiftIdeaRow).where(GiftIdeaRow.id == gift_idea_id))
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def mark_gift_idea_done(self, gift_idea_id: int) -> bool:
        result = self._session.execute(
            update(GiftIdeaRow).where(GiftIdeaRow.id == gift_idea_id).values(done=True)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def add_papercut(
        self,
        text: str | None,
        screen: str | None,
        card: str | None,
        device_kind: str | None,
        build_version: str | None,
        events: list[dict[str, Any]],
        at: datetime,
    ) -> Papercut:
        row = PapercutRow(
            text=text,
            screen=screen,
            card=card,
            device_kind=device_kind,
            build_version=build_version,
            events=events,
            created_at=at,
        )
        self._session.add(row)
        self._session.flush()
        return _papercut(row)

    def list_papercuts(self) -> list[Papercut]:
        """Papercuts not dismissed, oldest first."""
        stmt = (
            select(PapercutRow).where(PapercutRow.dismissed_at.is_(None)).order_by(PapercutRow.id)
        )
        return [_papercut(r) for r in self._session.scalars(stmt)]

    def unfiled_papercuts(self, limit: int) -> list[Papercut]:
        """Papercuts not dismissed and not yet filed as an issue, oldest first."""
        stmt = (
            select(PapercutRow)
            .where(PapercutRow.dismissed_at.is_(None), PapercutRow.filed_at.is_(None))
            .order_by(PapercutRow.id)
            .limit(limit)
        )
        return [_papercut(r) for r in self._session.scalars(stmt)]

    def papercuts_filed_since(self, since: datetime) -> int:
        """Papercuts filed as issues at or after `since` (legacy rows have no issue number)."""
        stmt = select(func.count()).where(
            PapercutRow.issue_number.is_not(None), PapercutRow.filed_at >= since
        )
        return int(self._session.scalar(stmt) or 0)

    def mark_papercut_filed(self, papercut_id: int, issue_number: int, at: datetime) -> None:
        self._session.execute(
            update(PapercutRow)
            .where(PapercutRow.id == papercut_id)
            .values(issue_number=issue_number, filed_at=at)
        )
        self._session.flush()

    def papercuts_since(self, since: datetime) -> list[Papercut]:
        """Papercuts logged at or after `since`, dismissed or not, oldest first."""
        stmt = select(PapercutRow).where(PapercutRow.created_at >= since).order_by(PapercutRow.id)
        return [_papercut(r) for r in self._session.scalars(stmt)]

    def upsert_retyped(self, patterns: Sequence[Pattern], now: datetime) -> None:
        """Insert new patterns (status new, draft = first quote); refresh the numbers of known
        ones. Status and draft are kept; dismissed patterns are left entirely untouched.
        Also records `now` as the last scan, even when `patterns` is empty."""
        self._session.merge(RetypedScanRow(id=1, scanned_at=now))
        for p in patterns:
            row = self._session.scalar(
                select(RetypedPatternRow).where(RetypedPatternRow.fingerprint == p.fingerprint)
            )
            if row is None:
                self._session.add(
                    RetypedPatternRow(
                        fingerprint=p.fingerprint,
                        count=p.count,
                        first_seen=p.first_seen,
                        last_seen=p.last_seen,
                        quotes=list(p.quotes),
                        status="new",
                        draft_text=p.quotes[0] if p.quotes else None,
                        updated_at=now,
                    )
                )
            elif row.status != "dismissed":
                row.count = p.count
                row.first_seen = min(row.first_seen, p.first_seen)
                row.last_seen = max(row.last_seen, p.last_seen)
                row.quotes = list(p.quotes)
                row.updated_at = now
        self._session.flush()

    def last_retyped_scan(self) -> datetime | None:
        return self._session.scalar(select(RetypedScanRow.scanned_at))

    def list_retyped(self, status: str | None = None) -> list[RetypedPattern]:
        stmt = select(RetypedPatternRow).order_by(
            RetypedPatternRow.last_seen.desc(), RetypedPatternRow.id
        )
        if status is not None:
            stmt = stmt.where(RetypedPatternRow.status == status)
        return [_retyped(r) for r in self._session.scalars(stmt)]

    def get_retyped(self, pattern_id: int) -> RetypedPattern | None:
        row = self._session.get(RetypedPatternRow, pattern_id)
        return _retyped(row) if row is not None else None

    def set_retyped_status(self, pattern_id: int, status: str, at: datetime) -> bool:
        """Set new/accepted/dismissed; False if unknown. Raises ValueError on a bad status."""
        if status not in RETYPED_STATUSES:
            raise ValueError(f"unknown retyped status {status!r}")
        row = self._session.get(RetypedPatternRow, pattern_id)
        if row is None:
            return False
        row.status = status
        row.updated_at = at
        self._session.flush()
        return True

    def set_retyped_draft(self, pattern_id: int, draft_text: str, at: datetime) -> bool:
        row = self._session.get(RetypedPatternRow, pattern_id)
        if row is None:
            return False
        row.draft_text = draft_text
        row.updated_at = at
        self._session.flush()
        return True

    def filed_papercut_clusters(self) -> set[str]:
        return set(self._session.scalars(select(PapercutClusterRow.key)))

    def add_filed_papercut_cluster(self, key: str, issue_number: int, at: datetime) -> None:
        self._session.add(PapercutClusterRow(key=key, issue_number=issue_number, filed_at=at))
        self._session.flush()

    def dismiss_papercut(self, papercut_id: int, at: datetime) -> bool:
        """Dismiss an undismissed papercut; False if it is unknown or already dismissed."""
        result = self._session.execute(
            update(PapercutRow)
            .where(PapercutRow.id == papercut_id, PapercutRow.dismissed_at.is_(None))
            .values(dismissed_at=at)
        )
        return bool(getattr(result, "rowcount", 0))

    def add_parcel(self, tracking_number: str, label: str, at: datetime) -> Parcel | None:
        """Store a new parcel; None if the tracking number is already followed."""
        taken = self._session.scalar(
            select(ParcelRow.id).where(ParcelRow.tracking_number == tracking_number)
        )
        if taken is not None:
            return None
        row = ParcelRow(tracking_number=tracking_number, label=label, created_at=at)
        self._session.add(row)
        self._session.flush()
        return _parcel(row)

    def list_parcels(self) -> list[Parcel]:
        """Active parcels first (undelivered, then delivered), archived last; newest first."""
        stmt = select(ParcelRow).order_by(
            ParcelRow.archived, ParcelRow.delivered_at.is_not(None), ParcelRow.id.desc()
        )
        return [_parcel(r) for r in self._session.scalars(stmt)]

    def list_parcels_to_poll(self) -> list[Parcel]:
        """Parcels still on their way: not delivered and not archived, oldest first."""
        stmt = (
            select(ParcelRow)
            .where(ParcelRow.delivered_at.is_(None), ParcelRow.archived.is_(False))
            .order_by(ParcelRow.id)
        )
        return [_parcel(r) for r in self._session.scalars(stmt)]

    def record_parcel_poll(
        self,
        parcel_id: int,
        *,
        carrier: str | None,
        status: str | None = None,
        status_text: str | None = None,
        eta: datetime | None = None,
        last_event_at: datetime | None = None,
        delivered_at: datetime | None = None,
    ) -> None:
        """Store what a poll learned. Without `status` only the carrier is saved (a registration).

        `delivered_at` is only ever set once: a parcel that already has one keeps it.
        """
        row = self._session.get(ParcelRow, parcel_id)
        if row is None:
            return
        if carrier is not None:
            row.carrier = carrier
        if status is not None:
            row.status = status
            row.status_text = status_text
            row.eta = eta
            row.last_event_at = last_event_at
            if row.delivered_at is None:
                row.delivered_at = delivered_at
        self._session.flush()

    def archive_delivered_parcels(self, delivered_before: datetime) -> int:
        """Archive parcels delivered at or before the given time; how many were archived."""
        result = self._session.execute(
            update(ParcelRow)
            .where(ParcelRow.delivered_at <= delivered_before, ParcelRow.archived.is_(False))
            .values(archived=True)
        )
        return int(getattr(result, "rowcount", 0))

    def update_parcel(self, parcel_id: int, changes: dict[str, Any]) -> Parcel | None:
        """Set label, carrier and/or archived (PARCEL_EDITABLE); None if the parcel is unknown."""
        row = self._session.get(ParcelRow, parcel_id)
        if row is None:
            return None
        for key, value in changes.items():
            if key not in PARCEL_EDITABLE:
                raise ValueError(f"parcel field not editable: {key}")
            setattr(row, key, value)
        self._session.flush()
        return _parcel(row)

    def delete_parcel(self, parcel_id: int) -> bool:
        row = self._session.get(ParcelRow, parcel_id)
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True

    def add_tripwire(
        self, text: str, source: str, predicate: dict[str, Any], rearm: bool, at: datetime
    ) -> Tripwire:
        """Store a tripwire as given; validation of the predicate is homeserver.tripwires'."""
        row = TripwireRow(text=text, source=source, predicate=predicate, created_at=at, rearm=rearm)
        self._session.add(row)
        self._session.flush()
        return _tripwire(row)

    def list_tripwires(self, state: str = "open") -> list[Tripwire]:
        """`open`: not cancelled and not fired (or re-arming); `fired`: fired at least once.

        Cancelled tripwires are in neither list. Oldest first.
        """
        if state not in ("open", "fired"):
            raise ValueError("state must be 'open' or 'fired'")
        stmt = (
            select(TripwireRow).where(TripwireRow.cancelled_at.is_(None)).order_by(TripwireRow.id)
        )
        if state == "fired":
            stmt = stmt.where(TripwireRow.fired_at.is_not(None))
        else:
            stmt = stmt.where(TripwireRow.fired_at.is_(None) | TripwireRow.rearm.is_(True))
        return [_tripwire(r) for r in self._session.scalars(stmt)]

    def cancel_tripwire(self, tripwire_id: int, at: datetime) -> bool:
        """Cancel an uncancelled tripwire; False if it is unknown or already cancelled."""
        result = self._session.execute(
            update(TripwireRow)
            .where(TripwireRow.id == tripwire_id, TripwireRow.cancelled_at.is_(None))
            .values(cancelled_at=at)
        )
        return bool(getattr(result, "rowcount", 0))

    def fire_tripwire(
        self, tripwire_id: int, at: datetime, value: float, rearm_after: timedelta
    ) -> bool:
        """Fire a tripwire exactly once: a conditional update that only one caller can win.

        It applies to an uncancelled tripwire that never fired, or one with `rearm` that fired
        at least `rearm_after` ago. False when it did not apply (so no second notification).
        """
        result = self._session.execute(
            update(TripwireRow)
            .where(
                TripwireRow.id == tripwire_id,
                TripwireRow.cancelled_at.is_(None),
                TripwireRow.fired_at.is_(None)
                | (TripwireRow.rearm.is_(True) & (TripwireRow.fired_at <= at - rearm_after)),
            )
            .values(fired_at=at, fired_value=value)
        )
        return bool(getattr(result, "rowcount", 0))

    def list_unshown_tripwires(self) -> list[Tripwire]:
        """Fired, uncancelled tripwires whose latest firing was not shown yet; oldest first."""
        stmt = (
            select(TripwireRow)
            .where(
                TripwireRow.cancelled_at.is_(None),
                TripwireRow.fired_at.is_not(None),
                TripwireRow.shown_at.is_(None) | (TripwireRow.shown_at < TripwireRow.fired_at),
            )
            .order_by(TripwireRow.fired_at, TripwireRow.id)
        )
        return [_tripwire(r) for r in self._session.scalars(stmt)]

    def mark_tripwire_shown(self, tripwire_id: int, at: datetime) -> bool:
        """Record that the latest firing was shown; False if unknown, cancelled or not fired."""
        result = self._session.execute(
            update(TripwireRow)
            .where(
                TripwireRow.id == tripwire_id,
                TripwireRow.cancelled_at.is_(None),
                TripwireRow.fired_at.is_not(None),
            )
            .values(shown_at=at)
        )
        return bool(getattr(result, "rowcount", 0))

    def add_tripwire_sample(self, tripwire_id: int, at: datetime, value: float | None) -> None:
        self._session.add(TripwireSampleRow(tripwire_id=tripwire_id, at=at, value=value))
        self._session.flush()

    def tripwire_samples(
        self, tripwire_id: int, window_start: datetime
    ) -> list[tuple[datetime, float | None]]:
        """Samples from the latest one at or before `window_start` (the value then in force)
        onwards, oldest first."""
        anchor = self._session.scalars(
            select(TripwireSampleRow.at)
            .where(
                TripwireSampleRow.tripwire_id == tripwire_id, TripwireSampleRow.at <= window_start
            )
            .order_by(TripwireSampleRow.at.desc(), TripwireSampleRow.id.desc())
            .limit(1)
        ).first()
        stmt = select(TripwireSampleRow).where(TripwireSampleRow.tripwire_id == tripwire_id)
        if anchor is not None:
            stmt = stmt.where(TripwireSampleRow.at >= anchor)
        rows = self._session.scalars(stmt.order_by(TripwireSampleRow.at, TripwireSampleRow.id))
        return [(r.at, r.value) for r in rows]

    def prune_tripwire_samples(self, tripwire_id: int, window_start: datetime) -> None:
        """Drop samples older than the one anchoring the window."""
        keep = self.tripwire_samples(tripwire_id, window_start)
        if keep:
            self._session.execute(
                delete(TripwireSampleRow).where(
                    TripwireSampleRow.tripwire_id == tripwire_id,
                    TripwireSampleRow.at < keep[0][0],
                )
            )

    def add_goal(
        self,
        name: str,
        metric: str,
        target: float,
        unit: str | None,
        period_start: date,
        period_end: date,
        at: datetime,
    ) -> Goal:
        name = name.strip()
        if not name:
            raise ValueError("name must not be empty")
        if metric not in GOAL_METRICS:
            raise ValueError(f"unknown metric {metric!r}; known: {', '.join(GOAL_METRICS)}")
        if not target > 0:
            raise ValueError("target must be greater than 0")
        if period_end <= period_start:
            raise ValueError("period_end must be after period_start")
        row = GoalRow(
            name=name,
            metric=metric,
            target=target,
            unit=unit,
            period_start=period_start,
            period_end=period_end,
            created_at=at,
            archived=False,
        )
        self._session.add(row)
        self._session.flush()
        return _goal(row)

    def get_goal(self, goal_id: int) -> Goal | None:
        row = self._session.get(GoalRow, goal_id)
        return None if row is None else _goal(row)

    def list_goals(self, include_archived: bool = False) -> list[Goal]:
        stmt = select(GoalRow).order_by(GoalRow.id)
        if not include_archived:
            stmt = stmt.where(GoalRow.archived.is_(False))
        return [_goal(r) for r in self._session.scalars(stmt)]

    def archive_goal(self, goal_id: int) -> bool:
        result = self._session.execute(
            update(GoalRow).where(GoalRow.id == goal_id).values(archived=True)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def add_goal_entry(
        self, goal_id: int, amount: float, entry_date: date, note: str | None
    ) -> GoalEntry:
        goal = self._session.get(GoalRow, goal_id)
        if goal is None:
            raise ValueError(f"no goal with id {goal_id}")
        if goal.metric != "manual":
            raise ValueError("entries can only be added to manual goals")
        row = GoalEntryRow(goal_id=goal_id, amount=amount, entry_date=entry_date, note=note)
        self._session.add(row)
        self._session.flush()
        return _goal_entry(row)

    def list_goal_entries(self, goal_id: int) -> list[GoalEntry]:
        rows = self._session.scalars(
            select(GoalEntryRow).where(GoalEntryRow.goal_id == goal_id).order_by(GoalEntryRow.id)
        )
        return [_goal_entry(r) for r in rows]

    def add_trip(
        self,
        name: str,
        destination: str,
        start_date: date,
        end_date: date,
        note: str | None,
        pack_items: Sequence[str],
        at: datetime,
    ) -> Trip:
        name, destination = name.strip(), destination.strip()
        if not name or not destination:
            raise ValueError("name and destination must not be empty")
        if end_date < start_date:
            raise ValueError("end_date must not be before start_date")
        row = TripRow(
            name=name,
            destination=destination,
            start_date=start_date,
            end_date=end_date,
            note=note,
            created_at=at,
        )
        self._session.add(row)
        self._session.flush()
        for position, text_ in enumerate(pack_items):
            self._session.add(TripPackItemRow(trip_id=row.id, text=text_, position=position))
        self._session.flush()
        return _trip(row)

    def get_trip(self, trip_id: int) -> Trip | None:
        row = self._session.get(TripRow, trip_id)
        return None if row is None else _trip(row)

    def list_trips(self) -> list[Trip]:
        rows = self._session.scalars(select(TripRow).order_by(TripRow.start_date, TripRow.id))
        return [_trip(r) for r in rows]

    def update_trip(self, trip_id: int, changes: dict[str, Any]) -> Trip | None:
        """Apply the given trip fields; the date range must stay valid."""
        row = self._session.get(TripRow, trip_id)
        if row is None:
            return None
        for key in ("name", "destination"):
            if key in changes:
                value = str(changes[key]).strip()
                if not value:
                    raise ValueError(f"{key} must not be empty")
                changes[key] = value
        start = changes.get("start_date", row.start_date)
        end = changes.get("end_date", row.end_date)
        if end < start:
            raise ValueError("end_date must not be before start_date")
        for key in (
            "name",
            "destination",
            "lat",
            "lon",
            "geo_state",
            "start_date",
            "end_date",
            "note",
        ):
            if key in changes:
                setattr(row, key, changes[key])
        self._session.flush()
        return _trip(row)

    def delete_trip(self, trip_id: int) -> bool:
        """Delete the trip with its bookings and pack items."""
        self._session.execute(delete(TripBookingRow).where(TripBookingRow.trip_id == trip_id))
        self._session.execute(delete(TripPackItemRow).where(TripPackItemRow.trip_id == trip_id))
        result = self._session.execute(delete(TripRow).where(TripRow.id == trip_id))
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def add_trip_booking(
        self,
        trip_id: int,
        kind: str,
        title: str,
        reference: str | None,
        starts_at: datetime | None,
        note: str | None,
    ) -> TripBooking:
        if self._session.get(TripRow, trip_id) is None:
            raise ValueError(f"no trip with id {trip_id}")
        kind, title = kind.strip(), title.strip()
        if not kind or not title:
            raise ValueError("kind and title must not be empty")
        row = TripBookingRow(
            trip_id=trip_id,
            kind=kind,
            title=title,
            reference=reference,
            starts_at=starts_at,
            note=note,
        )
        self._session.add(row)
        self._session.flush()
        return _trip_booking(row)

    def list_trip_bookings(self, trip_id: int) -> list[TripBooking]:
        rows = self._session.scalars(
            select(TripBookingRow)
            .where(TripBookingRow.trip_id == trip_id)
            .order_by(TripBookingRow.starts_at.nulls_last(), TripBookingRow.id)
        )
        return [_trip_booking(r) for r in rows]

    def delete_trip_booking(self, trip_id: int, booking_id: int) -> bool:
        result = self._session.execute(
            delete(TripBookingRow).where(
                TripBookingRow.id == booking_id, TripBookingRow.trip_id == trip_id
            )
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def add_trip_pack_item(self, trip_id: int, text_: str) -> TripPackItem:
        if self._session.get(TripRow, trip_id) is None:
            raise ValueError(f"no trip with id {trip_id}")
        text_ = text_.strip()
        if not text_:
            raise ValueError("text must not be empty")
        last = self._session.scalar(
            select(func.max(TripPackItemRow.position)).where(TripPackItemRow.trip_id == trip_id)
        )
        row = TripPackItemRow(trip_id=trip_id, text=text_, position=0 if last is None else last + 1)
        self._session.add(row)
        self._session.flush()
        return _trip_pack_item(row)

    def list_trip_pack_items(self, trip_id: int) -> list[TripPackItem]:
        rows = self._session.scalars(
            select(TripPackItemRow)
            .where(TripPackItemRow.trip_id == trip_id)
            .order_by(TripPackItemRow.position, TripPackItemRow.id)
        )
        return [_trip_pack_item(r) for r in rows]

    def update_trip_pack_item(
        self, trip_id: int, item_id: int, changes: dict[str, Any]
    ) -> TripPackItem | None:
        """Toggle `packed` and/or rename (`text`); None when the item is not on that trip."""
        row = self._session.get(TripPackItemRow, item_id)
        if row is None or row.trip_id != trip_id:
            return None
        if "text" in changes:
            value = str(changes["text"]).strip()
            if not value:
                raise ValueError("text must not be empty")
            row.text = value
        if "packed" in changes:
            row.packed = bool(changes["packed"])
        self._session.flush()
        return _trip_pack_item(row)

    def delete_trip_pack_item(self, trip_id: int, item_id: int) -> bool:
        result = self._session.execute(
            delete(TripPackItemRow).where(
                TripPackItemRow.id == item_id, TripPackItemRow.trip_id == trip_id
            )
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def set_device_label(
        self, mac: str, name: str | None, known: bool, at: datetime
    ) -> DeviceLabel:
        """Create or replace the hub's own label for a device; MACs are stored lower case."""
        mac = mac.strip().lower()
        name = name.strip() if name else None
        if name is not None and len(name) > 100:
            raise ValueError("name is too long (max 100)")
        stmt = insert(NetworkDeviceLabelRow).values(
            mac=mac, name=name or None, known=known, updated_at=at
        )
        self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=["mac"],
                set_={
                    "name": stmt.excluded.name,
                    "known": stmt.excluded.known,
                    "updated_at": stmt.excluded.updated_at,
                },
            )
        )
        return DeviceLabel(mac, name or None, known, at)

    def list_device_labels(self) -> dict[str, DeviceLabel]:
        rows = self._session.scalars(select(NetworkDeviceLabelRow))
        return {r.mac: DeviceLabel(r.mac, r.name, r.known, r.updated_at) for r in rows}

    def add_circle_person(
        self,
        name: str,
        *,
        aliases: Sequence[str] = (),
        muted: bool = False,
        target_gap_days: int | None = None,
        birthday_id: int | None = None,
    ) -> CirclePerson:
        """Add an extra person, or (with `birthday_id`) an override row for a birthday person.

        Raises ValueError on invalid input or when the birthday person already has an override.
        """
        name = name.strip()
        if not name:
            raise ValueError("name must not be empty")
        _check_gap(target_gap_days)
        if birthday_id is not None:
            if self._session.get(PersonRow, birthday_id) is None:
                raise ValueError("unknown birthday person")
            taken = self._session.scalar(
                select(CirclePersonRow.id).where(CirclePersonRow.birthday_id == birthday_id)
            )
            if taken is not None:
                raise ValueError("that birthday person already has settings")
        row = CirclePersonRow(
            name=name,
            aliases=_clean_aliases(aliases),
            muted=muted,
            target_gap_days=target_gap_days,
            birthday_id=birthday_id,
        )
        self._session.add(row)
        self._session.flush()
        return _circle(row)

    def list_circle_people(self) -> list[CirclePerson]:
        rows = self._session.scalars(select(CirclePersonRow).order_by(CirclePersonRow.id))
        return [_circle(r) for r in rows]

    def update_circle_person(
        self,
        person_id: int,
        *,
        name: str = _UNSET,
        aliases: Sequence[str] = _UNSET,
        muted: bool = _UNSET,
        target_gap_days: int | None = _UNSET,
    ) -> CirclePerson | None:
        """Change the given fields only (pass None to clear the target gap)."""
        row = self._session.get(CirclePersonRow, person_id)
        if row is None:
            return None
        if name is not _UNSET:
            if not name.strip():
                raise ValueError("name must not be empty")
            row.name = name.strip()
        if aliases is not _UNSET:
            row.aliases = _clean_aliases(aliases)
        if muted is not _UNSET:
            row.muted = muted
        if target_gap_days is not _UNSET:
            _check_gap(target_gap_days)
            row.target_gap_days = target_gap_days
        self._session.flush()
        return _circle(row)

    def delete_circle_person(self, person_id: int) -> bool:
        result = self._session.execute(
            delete(CirclePersonRow).where(CirclePersonRow.id == person_id)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def mute_rhythm(self, key: str, at: datetime) -> None:
        """Mute a rhythm by its normalised key; muting twice keeps the first time."""
        key = key.strip()
        if not key or len(key) > 200:
            raise ValueError("rhythm key must be 1-200 characters")
        stmt = insert(RhythmMuteRow).values(key=key, muted_at=at)
        self._session.execute(stmt.on_conflict_do_nothing(index_elements=["key"]))

    def unmute_rhythm(self, key: str) -> bool:
        result = self._session.execute(
            delete(RhythmMuteRow).where(RhythmMuteRow.key == key.strip())
        )
        return bool(getattr(result, "rowcount", 0))

    def record_gap_read_feedback(self, item_id: str, action: str, at: datetime) -> None:
        """Store `read` or `skip` for an article. Repeating is a no-op, `read` beats `skip`."""
        if action not in ("read", "skip"):
            raise ValueError("action must be read or skip")
        stmt = insert(GapReadFeedbackRow).values(item_id=item_id, action=action, at=at)
        if action == "read":
            stmt = stmt.on_conflict_do_update(
                index_elements=["item_id"],
                set_={"action": "read", "at": at},
                where=GapReadFeedbackRow.action != "read",
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=["item_id"])
        self._session.execute(stmt)

    def confirm_fact(self, key: str, at: datetime) -> None:
        """Record that the fact was confirmed at `at` (overwrites an earlier confirmation)."""
        stmt = insert(FactConfirmationRow).values(key=key, confirmed_at=at)
        self._session.execute(
            stmt.on_conflict_do_update(index_elements=["key"], set_={"confirmed_at": at})
        )

    def list_fact_confirmations(self) -> dict[str, datetime]:
        """Every confirmation: fact key -> confirmed_at."""
        rows = self._session.execute(
            select(FactConfirmationRow.key, FactConfirmationRow.confirmed_at)
        )
        return {r[0]: r[1] for r in rows}

    def set_purchase_verdict(self, transaction_id: str, verdict: str, at: datetime) -> None:
        """Store (or overwrite) the yes/meh/no answer for a transaction."""
        if verdict not in ("yes", "meh", "no"):
            raise ValueError("verdict must be yes, meh or no")
        stmt = insert(PurchaseVerdictRow).values(
            transaction_id=transaction_id, verdict=verdict, answered_at=at
        )
        self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=["transaction_id"],
                set_={"verdict": verdict, "answered_at": at},
            )
        )

    def list_purchase_verdicts(self) -> dict[str, tuple[str, datetime]]:
        """Every answer: transaction id -> (verdict, answered_at)."""
        rows = self._session.execute(
            select(
                PurchaseVerdictRow.transaction_id,
                PurchaseVerdictRow.verdict,
                PurchaseVerdictRow.answered_at,
            )
        )
        return {r[0]: (r[1], r[2]) for r in rows}

    def set_series_answer(self, series_id: str, answer: str, at: datetime) -> None:
        """Store (or overwrite) the answer for a series; it is left alone for a quarter."""
        if answer not in SERIES_ANSWERS:
            raise ValueError("answer must be keep, fortnightly or end")
        until = at + timedelta(days=SERIES_SILENCE_DAYS)
        stmt = insert(SeriesAnswerRow).values(
            series_id=series_id, answer=answer, answered_at=at, silenced_until=until
        )
        self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=["series_id"],
                set_={"answer": answer, "answered_at": at, "silenced_until": until},
            )
        )

    def list_series_answers(self) -> dict[str, tuple[str, datetime, datetime]]:
        """Every answer: series id -> (answer, answered_at, silenced_until)."""
        rows = self._session.execute(
            select(
                SeriesAnswerRow.series_id,
                SeriesAnswerRow.answer,
                SeriesAnswerRow.answered_at,
                SeriesAnswerRow.silenced_until,
            )
        )
        return {r[0]: (r[1], r[2], r[3]) for r in rows}

    def add_shelf_decision(
        self,
        key: str,
        title: str,
        decision: str,
        at: datetime,
        *,
        until: datetime | None = None,
        freed_bytes: int | None = None,
    ) -> None:
        """Log a keep / remove / remind decision on a shelf title."""
        self._session.add(
            ShelfTrimDecisionRow(
                key=key, title=title, decision=decision, until=until, freed_bytes=freed_bytes, at=at
            )
        )

    def shelf_hidden_keys(self, now: datetime) -> set[str]:
        """Shelf titles not to propose: kept ones, removed ones and reminders still snoozed."""
        rows = self._session.execute(
            select(ShelfTrimDecisionRow.key).where(
                ShelfTrimDecisionRow.decision.in_(("keep", "remove"))
                | (ShelfTrimDecisionRow.until > now)
            )
        )
        return {r[0] for r in rows}

    def list_shelf_removals(self) -> list[ShelfTrimDecisionRow]:
        """The removal log, oldest first."""
        stmt = (
            select(ShelfTrimDecisionRow)
            .where(ShelfTrimDecisionRow.decision == "remove")
            .order_by(ShelfTrimDecisionRow.at, ShelfTrimDecisionRow.id)
        )
        return list(self._session.scalars(stmt))

    def mark_media(self, item_id: str, at: datetime, season: int = -1) -> None:
        """Mark a title or season (-1: whole title); one deleted earlier and back starts over."""
        stmt = insert(MediaMarkRow).values(
            item_id=item_id, season=season, marked_at=at, removed_at=None
        )
        self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=["item_id", "season"], set_={"marked_at": at, "removed_at": None}
            )
        )

    def unmark_media(self, item_id: str, season: int = -1) -> None:
        self._session.execute(
            delete(MediaMarkRow).where(
                MediaMarkRow.item_id == item_id,
                MediaMarkRow.season == season,
                MediaMarkRow.removed_at.is_(None),
            )
        )

    def set_media_removed(self, item_id: str, at: datetime, season: int = -1) -> None:
        """Record a deletion. Deleting a whole title drops its season marks."""
        if season == -1:
            self._session.execute(
                delete(MediaMarkRow).where(
                    MediaMarkRow.item_id == item_id,
                    MediaMarkRow.season != -1,
                    MediaMarkRow.removed_at.is_(None),
                )
            )
        self._session.execute(
            update(MediaMarkRow)
            .where(MediaMarkRow.item_id == item_id, MediaMarkRow.season == season)
            .values(removed_at=at)
        )

    def marked_media(self) -> set[tuple[str, int]]:
        stmt = select(MediaMarkRow.item_id, MediaMarkRow.season).where(
            MediaMarkRow.removed_at.is_(None)
        )
        return {(r[0], r[1]) for r in self._session.execute(stmt)}

    def removed_media(self, since: datetime) -> set[tuple[str, int]]:
        """Titles and seasons deleted at or after `since`."""
        stmt = select(MediaMarkRow.item_id, MediaMarkRow.season).where(
            MediaMarkRow.removed_at >= since
        )
        return {(r[0], r[1]) for r in self._session.execute(stmt)}

    def series_silenced_until(self) -> dict[str, datetime]:
        """Series id -> when its answer stops silencing it."""
        return {k: v[2] for k, v in self.list_series_answers().items()}

    def gap_read_hidden(self, now: datetime) -> set[str]:
        """Article ids not to offer: read ones, and skipped ones for 30 days from the skip."""
        cutoff = now - timedelta(days=GAP_SKIP_DAYS)
        rows = self._session.execute(
            select(GapReadFeedbackRow.item_id).where(
                (GapReadFeedbackRow.action == "read") | (GapReadFeedbackRow.at > cutoff)
            )
        )
        return {r[0] for r in rows}

    def get_welfare_state(self) -> WelfareStateRow | None:
        return self._session.get(WelfareStateRow, 1)

    def save_welfare_state(
        self,
        level: str,
        since: datetime,
        nudged_at: datetime | None,
        alerted_at: datetime | None,
        snooze_until: datetime | None,
    ) -> None:
        """Replace the single welfare state row."""
        values = {
            "level": level,
            "since": since,
            "nudged_at": nudged_at,
            "alerted_at": alerted_at,
            "snooze_until": snooze_until,
        }
        stmt = insert(WelfareStateRow).values(id=1, **values)
        self._session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=values))

    def add_fresh_start_offer(
        self,
        item_kind: str,
        item_id: str,
        item_name: str,
        days: int,
        restart_target: float,
        landmark_kind: str,
        landmark_date: date,
        landmark_label: str,
        at: datetime,
    ) -> FreshStartOffer:
        """Record an offer; offering the same item at the same landmark again returns the row."""
        stmt = insert(FreshStartOfferRow).values(
            item_kind=item_kind,
            item_id=item_id,
            item_name=item_name,
            days=days,
            restart_target=restart_target,
            landmark_kind=landmark_kind,
            landmark_date=landmark_date,
            landmark_label=landmark_label,
            status="offered",
            created_at=at,
        )
        self._session.execute(
            stmt.on_conflict_do_nothing(constraint="uq_fresh_start_offer_item_landmark")
        )
        row = self._session.scalars(
            select(FreshStartOfferRow).where(
                FreshStartOfferRow.item_kind == item_kind,
                FreshStartOfferRow.item_id == item_id,
                FreshStartOfferRow.landmark_date == landmark_date,
            )
        ).one()
        return _fresh_start_offer(row)

    def get_fresh_start_offer(self, offer_id: int) -> FreshStartOffer | None:
        row = self._session.get(FreshStartOfferRow, offer_id)
        return None if row is None else _fresh_start_offer(row)

    def list_fresh_start_offers(self) -> list[FreshStartOffer]:
        rows = self._session.scalars(select(FreshStartOfferRow).order_by(FreshStartOfferRow.id))
        return [_fresh_start_offer(r) for r in rows]

    def resolve_fresh_start_offer(self, offer_id: int, status: str, at: datetime) -> bool:
        """Mark an `offered` offer `restarted` or `dropped`; False when it is not open."""
        if status not in ("restarted", "dropped"):
            raise ValueError("status must be restarted or dropped")
        result = self._session.execute(
            update(FreshStartOfferRow)
            .where(FreshStartOfferRow.id == offer_id, FreshStartOfferRow.status == "offered")
            .values(status=status, resolved_at=at)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    def list_muted_rhythms(self) -> set[str]:
        return set(self._session.scalars(select(RhythmMuteRow.key)))

    def upsert_archive_item(
        self,
        bookmark_id: int,
        url: str,
        status: str,
        path: str | None,
        size: int | None,
        fetched_at: datetime | None,
        error: str | None,
    ) -> None:
        values = {
            "url": url,
            "status": status,
            "path": path,
            "bytes": size,
            "fetched_at": fetched_at,
            "error": error,
        }
        stmt = insert(ArchiveItemRow).values(bookmark_id=bookmark_id, **values)
        self._session.execute(
            stmt.on_conflict_do_update(index_elements=["bookmark_id"], set_=values)
        )

    def upsert_search_docs(self, source: str, docs: list[SearchDoc]) -> int:
        """Insert or update these index rows of `source`; returns how many docs were written."""
        unique = {d.ref: d for d in docs}
        rows = [
            {
                "source": source,
                "ref": d.ref,
                "title": d.title,
                "body": d.body,
                "day": d.day,
                "url_hint": d.url_hint,
            }
            for d in unique.values()
        ]
        for i in range(0, len(rows), 1000):  # stay far below the bind-parameter limit
            stmt = insert(SearchIndexRow).values(rows[i : i + 1000])
            self._session.execute(
                stmt.on_conflict_do_update(
                    constraint="uq_search_index_key",
                    set_={
                        "title": stmt.excluded.title,
                        "body": stmt.excluded.body,
                        "day": stmt.excluded.day,
                        "url_hint": stmt.excluded.url_hint,
                    },
                )
            )
        return len(unique)

    def delete_search_docs(self, source: str, refs: list[str]) -> int:
        """Remove these index rows of `source`; returns how many existed."""
        if not refs:
            return 0
        result = self._session.execute(
            delete(SearchIndexRow).where(
                SearchIndexRow.source == source, SearchIndexRow.ref.in_(refs)
            )
        )
        return int(result.rowcount)  # type: ignore[attr-defined]

    def sync_search_source(self, source: str, docs: list[SearchDoc]) -> tuple[int, int]:
        """Make the index rows of `source` exactly `docs`; returns (upserted, deleted)."""
        written = self.upsert_search_docs(source, docs)
        unique = {d.ref for d in docs}
        gone = delete(SearchIndexRow).where(SearchIndexRow.source == source)
        if unique:
            gone = gone.where(SearchIndexRow.ref.not_in(list(unique)))
        deleted = int(self._session.execute(gone).rowcount)  # type: ignore[attr-defined]
        return written, deleted

    def note_shas(self) -> dict[str, str]:
        """Stored Obsidian notes: path -> sha of the file as last indexed."""
        return dict(self._session.execute(select(NoteRow.path, NoteRow.sha)).all())

    def list_note_meta(self) -> list[NoteMeta]:
        """Every indexed note, newest first (ties by path)."""
        stmt = select(NoteRow).order_by(NoteRow.mtime.desc(), NoteRow.path)
        return [
            NoteMeta(r.path, r.title, list(r.tags), list(r.links), r.mtime)
            for r in self._session.scalars(stmt)
        ]

    def upsert_notes(self, rows: list[dict[str, Any]]) -> None:
        """Rows with path, title, tags, links, mtime, sha, indexed_at."""
        for i in range(0, len(rows), 500):
            stmt = insert(NoteRow).values(rows[i : i + 500])
            self._session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["path"],
                    set_={
                        k: getattr(stmt.excluded, k)
                        for k in ("title", "tags", "links", "mtime", "sha", "indexed_at")
                    },
                )
            )

    def delete_notes(self, paths: list[str]) -> int:
        if not paths:
            return 0
        result = self._session.execute(delete(NoteRow).where(NoteRow.path.in_(paths)))
        return int(result.rowcount)  # type: ignore[attr-defined]

    def list_archive_statuses(self) -> dict[int, str]:
        rows = self._session.execute(select(ArchiveItemRow.bookmark_id, ArchiveItemRow.status))
        return {int(row[0]): row[1] for row in rows}

    def list_archive_copies(self) -> set[int]:
        """Ids of bookmarks with a local copy on disk (saved, or kept after going missing)."""
        rows = self._session.scalars(
            select(ArchiveItemRow.bookmark_id).where(
                ArchiveItemRow.path.is_not(None), ArchiveItemRow.status.in_(("saved", "gone"))
            )
        )
        return {int(r) for r in rows}

    def get_archive_item(self, bookmark_id: int) -> ArchiveItem | None:
        row = self._session.get(ArchiveItemRow, bookmark_id)
        if row is None:
            return None
        self._session.refresh(row)
        return ArchiveItem(
            row.bookmark_id, row.url, row.status, row.path, row.bytes, row.fetched_at, row.error
        )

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

    def add_audit(
        self,
        *,
        at: datetime,
        actor: str,
        action: str,
        issue_number: int,
        previous_labels: list[str],
        previous_state: str = "open",
    ) -> AuditEntry:
        """Stage an audit row (flushed, not committed: the caller commits once GitHub succeeded)."""
        row = AdminAuditRow(
            at=at,
            actor=actor,
            action=action,
            issue_number=issue_number,
            previous_labels=previous_labels,
            previous_state=previous_state,
        )
        self._session.add(row)
        self._session.flush()
        return _audit(row)

    def latest_undoable_audit(self) -> AuditEntry | None:
        row = self._session.scalars(
            select(AdminAuditRow)
            .where(AdminAuditRow.undone_at.is_(None), AdminAuditRow.action.in_(UNDOABLE_ACTIONS))
            .order_by(AdminAuditRow.id.desc())
            .limit(1)
        ).first()
        return None if row is None else _audit(row)

    def get_audit(self, audit_id: int) -> AuditEntry | None:
        row = self._session.get(AdminAuditRow, audit_id)
        return None if row is None else _audit(row)

    def has_later_undoable_audit(self, issue_number: int, after_id: int) -> bool:
        """True when the issue has a newer action that is still in force (not undone)."""
        row = self._session.scalars(
            select(AdminAuditRow.id)
            .where(
                AdminAuditRow.issue_number == issue_number,
                AdminAuditRow.id > after_id,
                AdminAuditRow.undone_at.is_(None),
                AdminAuditRow.action.in_(UNDOABLE_ACTIONS),
            )
            .limit(1)
        ).first()
        return row is not None

    def mark_audit_undone(self, audit_id: int, at: datetime) -> None:
        self._session.execute(
            update(AdminAuditRow).where(AdminAuditRow.id == audit_id).values(undone_at=at)
        )

    def mcp_calls_per_source(self, since: date) -> dict[str, int]:
        """MCP calls per hub source (from each call's tagged sources) on or after day `since`."""
        rows = self._session.execute(
            text(
                "SELECT s AS source, count(*) FROM mcp_call, "
                "jsonb_array_elements_text(sources) AS s "
                "WHERE at >= :since GROUP BY s"
            ),
            {"since": datetime.combine(since, datetime.min.time(), tzinfo=UTC)},
        )
        return {str(src): int(n) for src, n in rows}

    def run_rollup(self, since: date) -> dict[str, RunRollup]:
        """Per source: runs, failed runs and rows stored since day `since` (backfills left out),
        and the day of its very first run ever logged."""
        start = datetime.combine(since, datetime.min.time(), tzinfo=UTC)
        window = self._session.execute(
            select(
                SourceRunRow.source,
                func.count(),
                func.count().filter(SourceRunRow.ok.is_(False)),
                func.coalesce(func.sum(SourceRunRow.records), 0),
            )
            .where(SourceRunRow.started_at >= start, SourceRunRow.backfill.is_(False))
            .group_by(SourceRunRow.source)
        ).all()
        first = dict(
            self._session.execute(
                select(SourceRunRow.source, func.min(SourceRunRow.started_at))
                .where(SourceRunRow.backfill.is_(False))
                .group_by(SourceRunRow.source)
            ).all()
        )
        return {
            src: RunRollup(int(n), int(bad), int(rec), first[src].date())
            for src, n, bad, rec in window
        }

    def list_audit(self, limit: int = 50) -> list[AuditEntry]:
        rows = self._session.scalars(
            select(AdminAuditRow).order_by(AdminAuditRow.id.desc()).limit(limit)
        )
        return [_audit(r) for r in rows]

    def record_mcp_call(
        self,
        at: datetime,
        *,
        principal_kind: str,
        token_name: str,
        tool: str,
        sensitivity: str,
        sources: list[str],
        rows: int,
        size: int,
        duration_ms: int,
        args_hash: str,
        ok: bool,
    ) -> None:
        """Add one exposure-ledger row (metadata only); the caller commits."""
        self._session.add(
            McpCallRow(
                at=at,
                principal_kind=principal_kind,
                token_name=token_name[:64],
                tool=tool[:64],
                sensitivity=sensitivity,
                sources=sources,
                rows=rows,
                bytes=size,
                duration_ms=duration_ms,
                args_hash=args_hash,
                ok=ok,
            )
        )

    def rollup_mcp_calls(self, since_day: date) -> int:
        """Rebuild the daily rollup for every day from `since_day` (UTC) on from the raw rows.

        Idempotent: each (day, token, tool, sensitivity) row is replaced by a fresh aggregate.
        """
        day = func.date(func.timezone("UTC", McpCallRow.at))
        errors = func.count().filter(McpCallRow.ok.is_(False))
        agg = (
            select(
                day.label("day"),
                McpCallRow.token_name,
                McpCallRow.tool,
                McpCallRow.sensitivity,
                func.count().label("calls"),
                errors.label("errors"),
                func.coalesce(func.sum(McpCallRow.rows), 0).label("rows"),
                func.coalesce(func.sum(McpCallRow.bytes), 0).label("bytes"),
            )
            .where(day >= since_day)
            .group_by(day, McpCallRow.token_name, McpCallRow.tool, McpCallRow.sensitivity)
        )
        stmt = insert(McpCallDailyRow).from_select(
            ["day", "token_name", "tool", "sensitivity", "calls", "errors", "rows", "bytes"], agg
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_mcp_call_daily_key",
            set_={c: getattr(stmt.excluded, c) for c in ("calls", "errors", "rows", "bytes")},
        )
        return int(getattr(self._session.execute(stmt), "rowcount", 0) or 0)

    def last_mcp_rollup_day(self) -> date | None:
        return self._session.scalar(select(func.max(McpCallDailyRow.day)))

    def earliest_mcp_call(self) -> datetime | None:
        return self._session.scalar(select(func.min(McpCallRow.at)))

    def record_mcp_pairs(self) -> int:
        """Remember each (token, tool) pair's first call; pairs already known are left alone."""
        agg = select(
            McpCallRow.token_name,
            McpCallRow.tool,
            func.min(McpCallRow.sensitivity),
            func.min(McpCallRow.at),
        ).group_by(McpCallRow.token_name, McpCallRow.tool)
        stmt = insert(McpPairRow).from_select(
            ["token_name", "tool", "sensitivity", "first_at"], agg
        )
        stmt = stmt.on_conflict_do_nothing()
        return int(getattr(self._session.execute(stmt), "rowcount", 0) or 0)

    def new_mcp_pairs(
        self, since: datetime, until: datetime, sensitivities: Collection[str]
    ) -> list[McpPairRow]:
        """Pairs first seen in (since, until] whose tool has one of the given sensitivities."""
        return list(
            self._session.scalars(
                select(McpPairRow)
                .where(
                    McpPairRow.first_at > since,
                    McpPairRow.first_at <= until,
                    McpPairRow.sensitivity.in_(list(sensitivities)),
                )
                .order_by(McpPairRow.first_at, McpPairRow.token_name, McpPairRow.tool)
            )
        )

    def purge_mcp_calls(self, before: datetime) -> int:
        result = self._session.execute(delete(McpCallRow).where(McpCallRow.at < before))
        return int(getattr(result, "rowcount", 0) or 0)

    def list_mcp_daily(self, since_day: date) -> list[McpCallDailyRow]:
        return list(
            self._session.scalars(
                select(McpCallDailyRow)
                .where(McpCallDailyRow.day >= since_day)
                .order_by(
                    McpCallDailyRow.day.desc(),
                    McpCallDailyRow.token_name,
                    McpCallDailyRow.tool,
                )
            )
        )

    def create_api_token(
        self,
        *,
        token_id: str,
        name: str,
        scope: str,
        secret_hash: str,
        created_at: datetime,
        expires_at: datetime | None,
    ) -> ApiToken:
        row = ApiTokenRow(
            id=token_id,
            name=name,
            scope=scope,
            secret_hash=secret_hash,
            created_at=created_at,
            expires_at=expires_at,
        )
        self._session.add(row)
        self._session.flush()
        return _api_token(row)

    def get_api_token(self, token_id: str) -> ApiToken | None:
        row = self._session.get(ApiTokenRow, token_id)
        return None if row is None else _api_token(row)

    def list_api_tokens(self) -> list[ApiToken]:
        rows = self._session.scalars(select(ApiTokenRow).order_by(ApiTokenRow.created_at))
        return [_api_token(r) for r in rows]

    def revoke_api_token(self, name_or_id: str, at: datetime) -> bool:
        """Revoke by name or id; False when nothing active matched."""
        result = self._session.execute(
            update(ApiTokenRow)
            .where(
                (ApiTokenRow.id == name_or_id) | (ApiTokenRow.name == name_or_id),
                ApiTokenRow.revoked_at.is_(None),
            )
            .values(revoked_at=at)
        )
        return bool(getattr(result, "rowcount", 0))

    def touch_api_token(self, token_id: str, at: datetime) -> None:
        self._session.execute(
            update(ApiTokenRow).where(ApiTokenRow.id == token_id).values(last_used_at=at)
        )

    def add_auth_event(
        self,
        *,
        at: datetime,
        event: str,
        client: str,
        path: str | None,
        reason: str | None,
        status: int | None,
        proxied: bool,
    ) -> None:
        self._session.add(
            AuthEventRow(
                at=at,
                event=event,
                client=client[:64],
                path=path[:128] if path else None,
                reason=reason[:128] if reason else None,
                status=status,
                proxied=proxied,
            )
        )
        self._session.flush()

    def add_ui_events(self, counts: dict[tuple[date, str, str, str], int]) -> None:
        """Add to the daily counts, keyed (day, card_id, kind, device_id); upserts."""
        for (day, card_id, kind, device_id), n in sorted(counts.items()):
            stmt = insert(UiEventDailyRow).values(
                day=day, card_id=card_id, kind=kind, device_id=device_id, count=n
            )
            stmt = stmt.on_conflict_do_update(
                constraint="uq_ui_event_daily_key",
                set_={"count": UiEventDailyRow.count + stmt.excluded.count},
            )
            self._session.execute(stmt)

    def list_ui_event_rows(self, since: date) -> list[tuple[date, str, str, int]]:
        """Daily counts since `since`, summed over devices: (day, card_id, kind, count)."""
        stmt = (
            select(
                UiEventDailyRow.day,
                UiEventDailyRow.card_id,
                UiEventDailyRow.kind,
                func.sum(UiEventDailyRow.count),
            )
            .where(UiEventDailyRow.day >= since)
            .group_by(UiEventDailyRow.day, UiEventDailyRow.card_id, UiEventDailyRow.kind)
            .order_by(UiEventDailyRow.day, UiEventDailyRow.card_id, UiEventDailyRow.kind)
        )
        return [(d, c, k, int(n)) for d, c, k, n in self._session.execute(stmt)]

    def first_ui_event_day(self) -> date | None:
        """The earliest day with any UI event roll-up, None when there is none."""
        return self._session.scalar(select(func.min(UiEventDailyRow.day)))

    def first_mcp_daily_day(self) -> date | None:
        return self._session.scalar(select(func.min(McpCallDailyRow.day)))

    def list_ship_events(self, since: datetime) -> list[AgentShipEventRow]:
        """Merged PRs and closed/created issues from `since` (inclusive), oldest first."""
        stmt = (
            select(AgentShipEventRow)
            .where(AgentShipEventRow.occurred_at >= since)
            .order_by(
                AgentShipEventRow.occurred_at, AgentShipEventRow.kind, AgentShipEventRow.number
            )
        )
        return list(self._session.scalars(stmt))

    def list_ship_samples(self, since: date) -> list[ShipSampleRow]:
        """Daily ship-clock samples from `since` (inclusive), oldest first."""
        stmt = (
            select(ShipSampleRow)
            .where(ShipSampleRow.sample_date >= since)
            .order_by(ShipSampleRow.sample_date)
        )
        return list(self._session.scalars(stmt))

    def list_taste_rows(self) -> list[TasteDecisionRow]:
        """All taste rows, struck ones included (callers filter)."""
        return list(self._session.scalars(select(TasteDecisionRow)))

    def set_taste_struck(self, issue_number: int, struck: bool) -> bool | None:
        """Set `struck`; None when the issue is unknown, else True when the value changed."""
        row = self._session.get(TasteDecisionRow, issue_number)
        if row is None:
            return None
        changed = row.struck != struck
        row.struck = struck
        self._session.flush()
        return changed

    def retire_ui_card(self, card_id: str, at: datetime) -> bool:
        """Retire a card; True when it was not retired before (the first time is kept)."""
        stmt = (
            insert(UiCardRetiredRow)
            .values(card_id=card_id, retired_at=at)
            .on_conflict_do_nothing(index_elements=["card_id"])
            .returning(UiCardRetiredRow.card_id)
        )
        return self._session.execute(stmt).first() is not None

    def restore_ui_card(self, card_id: str) -> bool:
        result = self._session.execute(
            delete(UiCardRetiredRow).where(UiCardRetiredRow.card_id == card_id)
        )
        return bool(getattr(result, "rowcount", 0))

    def list_retired_ui_cards(self) -> list[str]:
        return list(self._session.scalars(select(UiCardRetiredRow.card_id).order_by("card_id")))

    def add_capture(
        self, *, kind: str, text: str | None, url: str | None, app: str | None, at: datetime
    ) -> CaptureRow:
        row = CaptureRow(
            kind=kind,
            text=text,
            url=url,
            app=app,
            created_at=at,
            status="new",
            archive_status="pending" if kind == "link" else None,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def set_capture_archive(
        self, capture_id: int, status: str, path: str | None, error: str | None
    ) -> None:
        row = self._session.get(CaptureRow, capture_id)
        if row is not None:
            row.archive_status = status
            row.archive_path = path
            row.archive_error = error
            self._session.flush()

    def get_capture(self, capture_id: int) -> CaptureRow | None:
        return self._session.get(CaptureRow, capture_id)

    def set_capture_status(self, capture_id: int, status: str) -> None:
        row = self._session.get(CaptureRow, capture_id)
        if row is not None:
            row.status = status
            self._session.flush()

    def find_recent_capture_by_url(self, url: str, since: datetime) -> CaptureRow | None:
        stmt = (
            select(CaptureRow)
            .where(CaptureRow.url == url, CaptureRow.created_at >= since)
            .order_by(CaptureRow.id)
            .limit(1)
        )
        return self._session.scalars(stmt).first()

    def list_captures(self, *, status: str | None, limit: int) -> list[CaptureRow]:
        stmt = select(CaptureRow).order_by(CaptureRow.created_at.desc(), CaptureRow.id.desc())
        if status is not None:
            stmt = stmt.where(CaptureRow.status == status)
        return list(self._session.scalars(stmt.limit(limit)))

    def list_new_captures_before(self, before: datetime) -> list[CaptureRow]:
        """Unprocessed captures created before `before`, oldest first."""
        stmt = (
            select(CaptureRow)
            .where(CaptureRow.status == "new", CaptureRow.created_at < before)
            .order_by(CaptureRow.created_at, CaptureRow.id)
        )
        return list(self._session.scalars(stmt))

    def prune_ui_events(self, before: date) -> int:
        result = self._session.execute(delete(UiEventDailyRow).where(UiEventDailyRow.day < before))
        return int(getattr(result, "rowcount", 0) or 0)

    def add_wish_event(
        self,
        ts: datetime,
        kind: str,
        name: str,
        outcome: str,
        duration_ms: int,
        term: str | None,
    ) -> None:
        self._session.add(
            WishEventRow(
                ts=ts, kind=kind, name=name, outcome=outcome, duration_ms=duration_ms, term=term
            )
        )

    def wish_events_since(self, since: datetime) -> list[WishEventRow]:
        return list(
            self._session.scalars(
                select(WishEventRow).where(WishEventRow.ts >= since).order_by(WishEventRow.id)
            )
        )

    def prune_wish_events(self, before: datetime) -> int:
        result = self._session.execute(delete(WishEventRow).where(WishEventRow.ts < before))
        return int(getattr(result, "rowcount", 0) or 0)

    def prune_auth_events(self, before: datetime) -> int:
        result = self._session.execute(delete(AuthEventRow).where(AuthEventRow.at < before))
        return int(getattr(result, "rowcount", 0) or 0)

    def add_whats_on_run_stat(
        self,
        adapter: str,
        at: datetime,
        events: int,
        valid_share: float,
        median_span_days: float | None,
        keep: int,
    ) -> None:
        """Store one adapter run and keep only the latest `keep` runs of that adapter."""
        self._session.add(
            WhatsOnRunStatRow(
                adapter=adapter[:48],
                at=at,
                events=events,
                valid_share=valid_share,
                median_span_days=median_span_days,
            )
        )
        self._session.flush()
        old = self._session.scalars(
            select(WhatsOnRunStatRow.id)
            .where(WhatsOnRunStatRow.adapter == adapter[:48])
            .order_by(WhatsOnRunStatRow.at.desc(), WhatsOnRunStatRow.id.desc())
            .offset(keep)
        ).all()
        if old:
            self._session.execute(delete(WhatsOnRunStatRow).where(WhatsOnRunStatRow.id.in_(old)))

    def whats_on_run_stats(self, adapter: str, limit: int) -> list[tuple[int, float, float | None]]:
        """(events, valid_share, median_span_days) of the latest runs, newest first."""
        rows = self._session.execute(
            select(
                WhatsOnRunStatRow.events,
                WhatsOnRunStatRow.valid_share,
                WhatsOnRunStatRow.median_span_days,
            )
            .where(WhatsOnRunStatRow.adapter == adapter[:48])
            .order_by(WhatsOnRunStatRow.at.desc(), WhatsOnRunStatRow.id.desc())
            .limit(limit)
        )
        return [(r[0], r[1], r[2]) for r in rows]

    def list_auth_sessions(self, now: datetime) -> list[AuthSession]:
        """Sessions that are neither revoked nor expired, newest first."""
        rows = self._session.scalars(
            select(AuthSessionRow)
            .where(AuthSessionRow.revoked_at.is_(None), AuthSessionRow.expires_at > now)
            .order_by(AuthSessionRow.created_at.desc())
        )
        return [_auth_session(r) for r in rows]

    def revoke_auth_session_ref(self, ref: str, at: datetime) -> bool:
        """Revoke the one active session whose id starts with `ref`; False if none or several."""
        hits = list(
            self._session.scalars(
                select(AuthSessionRow).where(
                    AuthSessionRow.id.startswith(ref, autoescape=True),
                    AuthSessionRow.revoked_at.is_(None),
                )
            )
        )
        if len(hits) != 1:
            return False
        hits[0].revoked_at = at
        self._session.flush()
        return True

    def create_auth_session(
        self,
        *,
        session_hash: str,
        subject: str,
        email: str | None,
        now: datetime,
        expires_at: datetime,
    ) -> AuthSession:
        row = AuthSessionRow(
            id=session_hash,
            subject=subject,
            email=email,
            created_at=now,
            last_seen_at=now,
            expires_at=expires_at,
        )
        self._session.add(row)
        self._session.flush()
        return _auth_session(row)

    def get_auth_session(self, session_hash: str) -> AuthSession | None:
        row = self._session.get(AuthSessionRow, session_hash)
        return None if row is None else _auth_session(row)

    def touch_auth_session(self, session_hash: str, now: datetime) -> None:
        self._session.execute(
            update(AuthSessionRow).where(AuthSessionRow.id == session_hash).values(last_seen_at=now)
        )

    def revoke_auth_session(self, session_hash: str, at: datetime) -> None:
        self._session.execute(
            update(AuthSessionRow)
            .where(AuthSessionRow.id == session_hash, AuthSessionRow.revoked_at.is_(None))
            .values(revoked_at=at)
        )

    def revoke_all_auth_sessions(self, at: datetime) -> int:
        result = self._session.execute(
            update(AuthSessionRow).where(AuthSessionRow.revoked_at.is_(None)).values(revoked_at=at)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    # --- contrarian pick -------------------------------------------------------------------

    def get_place(self, norm_name: str) -> PlaceRow | None:
        return self._session.scalar(select(PlaceRow).where(PlaceRow.norm_name == norm_name))

    def known_place_names(self) -> set[str]:
        """Normalised names of the places that have a coordinate."""
        return set(
            self._session.scalars(select(PlaceRow.norm_name).where(PlaceRow.lat.is_not(None)))
        )

    def save_place(
        self,
        norm_name: str,
        name: str,
        source: str,
        lat: float | None,
        lon: float | None,
        at: datetime,
    ) -> PlaceRow | None:
        """Insert or refresh a place (a miss has no coordinate); returns it only when found."""
        stmt = insert(PlaceRow).values(
            norm_name=norm_name, name=name, source=source, lat=lat, lon=lon, geocoded_at=at
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["norm_name"],
            set_={"lat": lat, "lon": lon, "geocoded_at": at},
        )
        self._session.execute(stmt)
        self._session.flush()
        place = self.get_place(norm_name)
        if place is not None:
            self._session.refresh(place)
        return place if place is not None and place.lat is not None else None

    def contrarian_for_month(self, month: str) -> ContrarianPickRow | None:
        return self._session.scalar(
            select(ContrarianPickRow).where(ContrarianPickRow.month == month)
        )

    def contrarian_by_id(self, pick_id: int) -> ContrarianPickRow | None:
        return self._session.get(ContrarianPickRow, pick_id)

    def contrarian_recent(self, limit: int = 12) -> list[ContrarianPickRow]:
        """Newest month first, no-pick rows included."""
        return list(
            self._session.scalars(
                select(ContrarianPickRow).order_by(ContrarianPickRow.month.desc()).limit(limit)
            )
        )

    def add_contrarian(self, row: ContrarianPickRow) -> ContrarianPickRow:
        self._session.add(row)
        self._session.flush()
        return row

    # --- ui layout -------------------------------------------------------------------------

    def lock_ui_layout(self) -> None:
        """Serialise writers until commit, so two saves cannot both pass the version check."""
        self._session.execute(text("LOCK TABLE ui_layout IN EXCLUSIVE MODE"))

    def latest_ui_layout(self) -> UiLayoutRow | None:
        return self._session.scalar(
            select(UiLayoutRow).order_by(UiLayoutRow.version.desc()).limit(1)
        )

    def has_ui_layout(self, version: int) -> bool:
        return self._session.get(UiLayoutRow, version) is not None

    def add_ui_layout(self, base_version: int | None, doc: dict[str, Any], at: datetime) -> None:
        self._session.add(UiLayoutRow(base_version=base_version, doc=doc, created_at=at))
        self._session.flush()

    def delete_ui_layout(self, version: int) -> None:
        self._session.execute(delete(UiLayoutRow).where(UiLayoutRow.version == version))

    def prune_ui_layout(self, keep: int) -> None:
        kept = select(UiLayoutRow.version).order_by(UiLayoutRow.version.desc()).limit(keep)
        self._session.execute(delete(UiLayoutRow).where(UiLayoutRow.version.not_in(kept)))
