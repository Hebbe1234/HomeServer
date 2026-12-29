from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class RecordRow(Base):
    __tablename__ = "records"
    __table_args__ = (UniqueConstraint("source", "kind", "external_id", name="uq_records_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(64))
    external_id: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Set on insert and kept by later upserts, unlike `observed_at`.
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class SourceStatusRow(Base):
    __tablename__ = "source_status"

    source: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_success: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    last_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthTokenRow(Base):
    __tablename__ = "oauth_token"

    provider: Mapped[str] = mapped_column(String(64), primary_key=True)
    refresh_token: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PersonRow(Base):
    __tablename__ = "person"
    __table_args__ = (
        CheckConstraint("birth_month BETWEEN 1 AND 12", name="ck_person_month"),
        CheckConstraint("birth_day BETWEEN 1 AND 31", name="ck_person_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    birth_month: Mapped[int] = mapped_column(SmallInteger)
    birth_day: Mapped[int] = mapped_column(SmallInteger)
    birth_year: Mapped[int | None] = mapped_column(SmallInteger)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GiftIdeaRow(Base):
    __tablename__ = "gift_idea"

    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    done: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class GoalRow(Base):
    __tablename__ = "goal"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    metric: Mapped[str] = mapped_column(String(50))
    target: Mapped[float] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class GoalEntryRow(Base):
    __tablename__ = "goal_entry"

    id: Mapped[int] = mapped_column(primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goal.id", ondelete="CASCADE"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    entry_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class NetworkDeviceLabelRow(Base):
    """Hub-owned name and known flag for a network device (never written to the router)."""

    __tablename__ = "network_device_label"

    mac: Mapped[str] = mapped_column(String(17), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(100))
    known: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AdminAuditRow(Base):
    """One row per successful admin write action; `previous_labels` powers undo."""

    __tablename__ = "admin_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))
    issue_number: Mapped[int] = mapped_column(index=True)
    previous_labels: Mapped[list[str]] = mapped_column(JSONB)
    previous_state: Mapped[str] = mapped_column(String(16), default="open")
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class McpCallRow(Base):
    """Exposure ledger: one row per MCP tool call. Metadata only, never arguments or results."""

    __tablename__ = "mcp_call"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    principal_kind: Mapped[str] = mapped_column(String(16))
    token_name: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str] = mapped_column(String(64), index=True)
    sensitivity: Mapped[str] = mapped_column(String(16))
    sources: Mapped[list[str]] = mapped_column(JSONB)
    rows: Mapped[int] = mapped_column(Integer)
    bytes: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    args_hash: Mapped[str] = mapped_column(String(64))
    ok: Mapped[bool] = mapped_column(Boolean)


class McpCallDailyRow(Base):
    """Exposure ledger rollup per day, token, tool and sensitivity (outlives the raw rows)."""

    __tablename__ = "mcp_call_daily"
    __table_args__ = (
        UniqueConstraint("day", "token_name", "tool", "sensitivity", name="uq_mcp_call_daily_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    token_name: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str] = mapped_column(String(64))
    sensitivity: Mapped[str] = mapped_column(String(16))
    calls: Mapped[int] = mapped_column(Integer)
    errors: Mapped[int] = mapped_column(Integer)
    rows: Mapped[int] = mapped_column(Integer)
    bytes: Mapped[int] = mapped_column(Integer)


class McpPairRow(Base):
    """The first time a (token, tool) pair called the hub; written once, never updated."""

    __tablename__ = "mcp_pair_first_seen"

    token_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    tool: Mapped[str] = mapped_column(String(64), primary_key=True)
    sensitivity: Mapped[str] = mapped_column(String(16))
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ApiTokenRow(Base):
    """A machine token: only the SHA-256 of the secret is stored, the secret is shown once."""

    __tablename__ = "api_token"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(24))
    secret_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSessionRow(Base):
    """A browser session after Google sign-in; only the hash of the cookie value is stored."""

    __tablename__ = "auth_session"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject: Mapped[str] = mapped_column(String(128))
    email: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthEventRow(Base):
    """One auth event (denied request, sign-in, ...). Never secrets or headers."""

    __tablename__ = "auth_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    event: Mapped[str] = mapped_column(String(24))
    client: Mapped[str] = mapped_column(String(64))
    path: Mapped[str | None] = mapped_column(String(128))
    reason: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[int | None] = mapped_column()
    proxied: Mapped[bool] = mapped_column(default=False)


class WhatsOnRunStatRow(Base):
    """One What's on adapter run: count, valid share, median days ahead (drift sentinel)."""

    __tablename__ = "whats_on_run_stat"

    id: Mapped[int] = mapped_column(primary_key=True)
    adapter: Mapped[str] = mapped_column(String(48))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    events: Mapped[int] = mapped_column()
    valid_share: Mapped[float] = mapped_column(Float)
    median_span_days: Mapped[float | None] = mapped_column(Float)


class ArchiveItemRow(Base):
    """The local copy of one Instapaper bookmark's page (see sources/instapaper/archive.py)."""

    __tablename__ = "archive_item"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'saved', 'blocked', 'failed', 'gone')", name="ck_archive_status"
        ),
    )

    bookmark_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), index=True)
    path: Mapped[str | None] = mapped_column(Text)
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class NoteRow(Base):
    """One Obsidian note's metadata (never its text; see sources/obsidian/source.py)."""

    __tablename__ = "note"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    path: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    links: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    mtime: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sha: Mapped[str] = mapped_column(String(64))
    indexed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RhythmMuteRow(Base):
    """A rhythm (normalised cluster key) the owner muted; muted rhythms never show as overdue."""

    __tablename__ = "rhythm_mute"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    muted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CirclePersonRow(Base):
    """A person tracked by the circle: an extra person, or an override for a birthday person."""

    __tablename__ = "circle_person"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    muted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    target_gap_days: Mapped[int | None] = mapped_column(Integer)
    birthday_id: Mapped[int | None] = mapped_column(
        ForeignKey("person.id", ondelete="SET NULL"), unique=True
    )


class SearchIndexRow(Base):
    """One searchable thing (see search/indexer.py); `tsv` is generated by the database."""

    __tablename__ = "search_index"
    __table_args__ = (UniqueConstraint("source", "ref", name="uq_search_index_key"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(String(64))
    ref: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, server_default="")
    day: Mapped[date | None] = mapped_column(Date)
    url_hint: Mapped[str | None] = mapped_column(Text)
    tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('danish', immutable_unaccent(title || ' ' || body))", persisted=True),
    )


class SealedEveningRow(Base):
    """One sealed evening per month (see sealed.py, sealed_job.py).

    `event` is the picked event snapshot and `alternatives` the runners-up; neither is shown
    before `reveal_at`.
    """

    __tablename__ = "sealed_evening"
    __table_args__ = (
        CheckConstraint(
            "status IN ('sealed', 'revealed', 'swapped', 'vetoed', 'rated')",
            name="ck_sealed_evening_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    month: Mapped[str] = mapped_column(String(7), unique=True)  # YYYY-MM, home zone
    event: Mapped[dict[str, Any]] = mapped_column(JSONB)
    evening: Mapped[date] = mapped_column(Date)
    reveal_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), server_default="sealed")
    alternatives: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    rating: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FreshStartOfferRow(Base):
    """A fresh-start offer (see fresh_start_state.py): a lapsed goal or rhythm and the landmark.

    `item_id` is the goal id or the rhythm key. A `dropped` item is never offered again.
    """

    __tablename__ = "fresh_start_offer"
    __table_args__ = (
        CheckConstraint("item_kind IN ('goal', 'rhythm')", name="ck_fresh_start_offer_kind"),
        CheckConstraint(
            "status IN ('offered', 'restarted', 'dropped')", name="ck_fresh_start_offer_status"
        ),
        UniqueConstraint(
            "item_kind", "item_id", "landmark_date", name="uq_fresh_start_offer_item_landmark"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    item_kind: Mapped[str] = mapped_column(String(8))
    item_id: Mapped[str] = mapped_column(String(200))
    item_name: Mapped[str] = mapped_column(Text)
    days: Mapped[int] = mapped_column(Integer)
    restart_target: Mapped[float] = mapped_column(Float)
    landmark_kind: Mapped[str] = mapped_column(String(8))
    landmark_date: Mapped[date] = mapped_column(Date, index=True)
    landmark_label: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), server_default="offered")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MootSuggestionRow(Base):
    """One suggestion that an open task is moot (see moot.py, moot_state.py).

    At most one row is open (partial unique index); `kept` rows are never suggested again.
    """

    __tablename__ = "moot_suggestion"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed', 'kept')", name="ck_moot_suggestion_status"),
        Index(
            "uq_moot_suggestion_open",
            "status",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_moot_suggestion_task", "task_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text, server_default="")
    signal: Mapped[str] = mapped_column(String(16))
    why: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), server_default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WelfareStateRow(Base):
    """The single row (id 1) holding the welfare episode state (see welfare_job.py)."""

    __tablename__ = "welfare_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_welfare_state_single"),
        CheckConstraint("level IN ('ok', 'nudge', 'alert')", name="ck_welfare_state_level"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    level: Mapped[str] = mapped_column(String(8))
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    nudged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snooze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UiEventDailyRow(Base):
    """UI interaction counts per day, card, kind and device (hashed id). No raw events."""

    __tablename__ = "ui_event_daily"
    __table_args__ = (
        UniqueConstraint("day", "card_id", "kind", "device_id", name="uq_ui_event_daily_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    card_id: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(16))
    device_id: Mapped[str] = mapped_column(String(64))
    count: Mapped[int] = mapped_column(default=0, server_default="0")


class UiCardRetiredRow(Base):
    """A UI card the owner retired; the web app hides it (see GET /ui-engagement)."""

    __tablename__ = "ui_card_retired"

    card_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    retired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CaptureRow(Base):
    """One thing shared to the hub (a link or a note) waiting to be triaged."""

    __tablename__ = "capture"
    __table_args__ = (
        CheckConstraint("kind IN ('link', 'text')", name="ck_capture_kind"),
        CheckConstraint(
            "status IN ('new', 'archived', 'task', 'dismissed')", name="ck_capture_status"
        ),
        Index("ix_capture_url_created_at", "url", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    app: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="new", server_default="new")
    # Archive of a link's page (sources/instapaper/archive.py statuses); None for text captures.
    archive_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    archive_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    archive_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class SourceRunRow(Base):
    """One run of a source: the run log behind the coverage view (GET /sources/gaps)."""

    __tablename__ = "source_run"
    __table_args__ = (Index("ix_source_run_source_started_at", "source", "started_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool] = mapped_column(Boolean)
    records: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    # A run by the gap healer: started_at is then the start of the day it filled in.
    backfill: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class TripwireRow(Base):
    """A "tell me when" rule: a predicate over the latest value of one source field."""

    __tablename__ = "tripwire"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(64))
    predicate: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rearm: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The value that made the latest firing true.
    fired_value: Mapped[float | None] = mapped_column(Float)
    # When the Day screen last showed the firing; earlier than fired_at means not shown yet.
    shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ParcelRow(Base):
    """A parcel followed through a tracking aggregator (see homeserver.parcels)."""

    __tablename__ = "parcel"

    id: Mapped[int] = mapped_column(primary_key=True)
    tracking_number: Mapped[str] = mapped_column(String(50), unique=True)
    carrier: Mapped[str | None] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(200), default="", server_default="")
    status: Mapped[str] = mapped_column(String(24), default="unknown", server_default="unknown")
    status_text: Mapped[str | None] = mapped_column(Text)
    eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PapercutRow(Base):
    """A one-line annoyance with the screen context it was logged in; dismissed rows are kept."""

    __tablename__ = "papercut"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str | None] = mapped_column(Text)
    screen: Mapped[str | None] = mapped_column(String(40))
    card: Mapped[str | None] = mapped_column(String(40))
    device_kind: Mapped[str | None] = mapped_column(String(20))
    build_version: Mapped[str | None] = mapped_column(String(64))
    # The last few UI events before the tap, as sent by the web app.
    events: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set once filed as a GitHub issue (rows that predate filing are marked so they never are).
    issue_number: Mapped[int | None] = mapped_column(Integer)
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PapercutClusterRow(Base):
    """A papercut cluster already filed as an issue; one row per key keeps filing idempotent."""

    __tablename__ = "papercut_cluster"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    issue_number: Mapped[int] = mapped_column(Integer)
    filed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RetypedPatternRow(Base):
    """A repeated instruction found by Retyped (#1080): fingerprint, counts, short quotes."""

    __tablename__ = "retyped_pattern"

    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    count: Mapped[int] = mapped_column(Integer)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    quotes: Mapped[list[str]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), server_default="new")
    draft_text: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RetypedScanRow(Base):
    """One row (id 1): when Retyped last scanned, also when it found nothing."""

    __tablename__ = "retyped_scan"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TripwireSampleRow(Base):
    """One observation of a tripwire's field, taken after a successful run of its source."""

    __tablename__ = "tripwire_sample"

    id: Mapped[int] = mapped_column(primary_key=True)
    tripwire_id: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[float | None] = mapped_column(Float)  # None: the field had no value


class HolidayYearRow(Base):
    """One year of public holidays for a country, as fetched from Nager.Date (see daykind.py)."""

    __tablename__ = "holiday_year"

    country: Mapped[str] = mapped_column(String(2), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    # ISO date -> local holiday name.
    holidays: Mapped[dict[str, str]] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(16))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClaimRow(Base):
    """A soft claim a note made ("typical drive 24 min"), to be graded later (see errata.py)."""

    __tablename__ = "claim"
    __table_args__ = (
        UniqueConstraint("kind", "subject_date", "grader_key", name="uq_claim_kind_date_grader"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    subject_date: Mapped[date] = mapped_column(Date, index=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    grader_key: Mapped[str] = mapped_column(String(64))
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(16))  # hit, miss, ungradable
    detail: Mapped[str | None] = mapped_column(Text)


class FieldFillRow(Base):
    """Per source, field and day: how many records had the field filled (see field_fill.py)."""

    __tablename__ = "field_fill"

    source: Mapped[str] = mapped_column(String(64), primary_key=True)
    field: Mapped[str] = mapped_column(String(64), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    filled: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)


class NoveltySnapshotRow(Base):
    """Weekly novelty index per domain: new keys / distinct keys in the last 30 days."""

    __tablename__ = "novelty_snapshot"

    week_start: Mapped[date] = mapped_column(Date, primary_key=True)  # Monday
    domain: Mapped[str] = mapped_column(String(32), primary_key=True)
    index: Mapped[float] = mapped_column(Float)
    new: Mapped[int] = mapped_column(Integer)
    distinct: Mapped[int] = mapped_column(Integer)


class BoxPetDayRow(Base):
    """The box pet's final mood of one local day; unknown days are stored but never healthy."""

    __tablename__ = "box_pet_day"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    mood: Mapped[str] = mapped_column(String(16))
    cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    healthy: Mapped[bool] = mapped_column(Boolean)


class CompanyDayRow(Base):
    """One local day of the company ledger (visit level); pruned after 90 days. Guest devices
    are salted hashes only."""

    __tablename__ = "company_day"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    evening_with_company: Mapped[bool] = mapped_column(Boolean)
    shared_meals: Mapped[int] = mapped_column(Integer)
    visit_minutes: Mapped[int] = mapped_column(Integer)
    guest_hashes: Mapped[list[str]] = mapped_column(JSONB)


class CompanyWeekRow(Base):
    """Weekly rollup of the company ledger (counts and hours only), keyed by the Monday."""

    __tablename__ = "company_week"

    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    evenings_with_company: Mapped[int] = mapped_column(Integer)
    shared_meals: Mapped[int] = mapped_column(Integer)
    visit_hours: Mapped[float] = mapped_column(Float)
    guest_devices: Mapped[int] = mapped_column(Integer)


class EditionSnapshotRow(Base):
    """The Edition as built at 06:30 for one local date; never rewritten during the day."""

    __tablename__ = "edition_snapshot"

    local_date: Mapped[date] = mapped_column(Date, primary_key=True)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class WishEventRow(Base):
    """One MCP tool call or search and how it went (see homeserver.wish_log). No arguments."""

    __tablename__ = "wish_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # tool | search
    name: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(8))  # ok | empty | error | stale
    duration_ms: Mapped[int] = mapped_column(Integer)
    term: Mapped[str | None] = mapped_column(String(80))  # normalised, search only


class TasteDecisionRow(Base):
    """How the owner treated one `idea` issue (see homeserver.taste); `struck` is owner-set."""

    __tablename__ = "taste_decision"

    issue_number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(16))
    themes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    days_waited: Mapped[int] = mapped_column(Integer)
    owner_quote: Mapped[str | None] = mapped_column(Text)
    struck: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BacklogIndexRow(Base):
    """One GitHub issue in the backlog map (see backlog.py); `tsv` is generated by the database.

    `updated_at` is GitHub's own timestamp, so the newest one is the next incremental `since`.
    """

    __tablename__ = "backlog_index"
    __table_args__ = (
        CheckConstraint("kind IN ('idea', 'epic', 'task')", name="ck_backlog_index_kind"),
        CheckConstraint("state IN ('open', 'built', 'rejected')", name="ck_backlog_index_state"),
        Index("ix_backlog_index_tsv", "tsv", postgresql_using="gin"),
    )

    number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    kind: Mapped[str] = mapped_column(String(8))
    state: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(Text)
    gist: Mapped[str] = mapped_column(Text, server_default="")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state_reason: Mapped[str | None] = mapped_column(String(16))
    parent: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('danish', immutable_unaccent(title || ' ' || gist))", persisted=True),
    )


class ShipSampleRow(Base):
    """One day's ship-clock sample: counts and hour medians only, never issue text."""

    __tablename__ = "ship_sample"

    sample_date: Mapped[date] = mapped_column(Date, primary_key=True)
    closed_agent: Mapped[int] = mapped_column(Integer)
    closed_human: Mapped[int] = mapped_column(Integer)
    median_merge_hours: Mapped[float | None] = mapped_column(Float)
    median_start_hours: Mapped[float | None] = mapped_column(Float)
    queue_length: Mapped[int] = mapped_column(Integer)
    stalled_human: Mapped[int] = mapped_column(Integer)
    avg_children: Mapped[float | None] = mapped_column(Float)
    sampled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ShipRunRow(Base):
    """One run of the ship-clock collector; failures keep the old samples and are logged here."""

    __tablename__ = "ship_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(String(200))


class AgentShipEventRow(Base):
    """A merged PR, closed issue or created issue with its timestamp; numbers only, no text."""

    __tablename__ = "agent_ship_event"

    kind: Mapped[str] = mapped_column(
        String(16), primary_key=True
    )  # merged_pr|closed_issue|created_issue
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    needs_human: Mapped[bool] = mapped_column(Boolean, default=False)


class CoolingItemRow(Base):
    """One thing in the cooling-off drawer (see homeserver.cooling_off)."""

    __tablename__ = "cooling_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    price_dkk: Mapped[int] = mapped_column(Integer)
    link: Mapped[str | None] = mapped_column(String(2000))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decide_on: Mapped[date] = mapped_column(Date)
    outcome: Mapped[str | None] = mapped_column(String(8))  # buy | drop
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snoozed_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class FactConfirmationRow(Base):
    """When the owner last confirmed a fact in the registry (see homeserver.facts)."""

    __tablename__ = "fact_confirmation"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AlmanacDismissalRow(Base):
    """The owner's dismiss or snooze for one almanac entry in one year (homeserver.almanac)."""

    __tablename__ = "almanac_dismissal"

    entry_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False)
    snoozed_until: Mapped[date | None] = mapped_column(Date)


class NewsDismissalRow(Base):
    """A breaking-news item the owner dismissed; remembered for 24 hours (homeserver.news)."""

    __tablename__ = "news_dismissal"

    item_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    dismissed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PurchaseVerdictRow(Base):
    """The owner's "was it worth it?" answer for one YNAB transaction (see homeserver.worth_it)."""

    __tablename__ = "purchase_verdict"

    transaction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    verdict: Mapped[str] = mapped_column(String(4))  # yes | meh | no
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("verdict IN ('yes', 'meh', 'no')", name="ck_purchase_verdict_verdict"),
    )


class ClimateDailyRow(Base):
    """One day of the climate base years: daily mean temperature and precipitation sum."""

    __tablename__ = "climate_daily"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    temp_mean: Mapped[float | None] = mapped_column(Float)
    precip_sum: Mapped[float | None] = mapped_column(Float)


class GapReadFeedbackRow(Base):
    """What the owner did with a gap-read offer: `read` (never again) or `skip` (30 days)."""

    __tablename__ = "gap_read_feedback"

    item_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    action: Mapped[str] = mapped_column(String(8))  # read | skip
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (CheckConstraint("action IN ('read', 'skip')", name="ck_gap_read_action"),)


class DownsamplePolicyRow(Base):
    """What may be rolled up per target (`records:<source>`); nothing runs unless approved."""

    __tablename__ = "downsample_policy"

    target: Mapped[str] = mapped_column(String(80), primary_key=True)
    keep_days: Mapped[int | None] = mapped_column(Integer)  # None = keep forever
    rollup: Mapped[str] = mapped_column(String(16))  # keep_forever | daily
    approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("rollup IN ('keep_forever', 'daily')", name="ck_downsample_rollup"),
        CheckConstraint(
            "(rollup = 'keep_forever') = (keep_days IS NULL)", name="ck_downsample_keep"
        ),
    )


class PruningAnswerRow(Base):
    """The owner's latest verdict for one source or screen; a re-answer replaces it."""

    __tablename__ = "pruning_answer"

    kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    verdict: Mapped[str] = mapped_column(String(10))
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The backlog issue a retire answer filed; keeps a repeated retire from filing a second one.
    issue_number: Mapped[int | None] = mapped_column(default=None)


class PruningSnapshotRow(Base):
    """A quarterly snapshot of the pruning review; the newest one decides whether it is due."""

    __tablename__ = "pruning_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    review: Mapped[dict[str, Any]] = mapped_column(JSONB)


class DeadSeriesSnapshotRow(Base):
    """A weekly snapshot of the dying-series candidates; the newest one is what the review shows."""

    __tablename__ = "dead_series_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    candidates: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)


class SeriesAnswerRow(Base):
    """The owner's answer for a dying recurring series (see homeserver.dead_series)."""

    __tablename__ = "series_answer"

    series_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    answer: Mapped[str] = mapped_column(String(16))  # keep | fortnightly | end
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    silenced_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("answer IN ('keep', 'fortnightly', 'end')", name="ck_series_answer_answer"),
    )


class ShelfTrimDecisionRow(Base):
    """One keep / remove / remind decision on a shelf title (see homeserver.shelf_trim)."""

    __tablename__ = "shelf_trim_decision"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64), index=True)  # arr inventory id, "radarr:12"
    title: Mapped[str] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(String(8))  # keep | remove | remind
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # remind only
    freed_bytes: Mapped[int | None] = mapped_column(BigInteger)  # remove only
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "decision IN ('keep', 'remove', 'remind')", name="ck_shelf_trim_decision_decision"
        ),
    )


class AlmanacStatusRow(Base):
    """Latest state of one almanac entry (next date, verification day) and its verify task.

    `task_for` is the `verified_on` the task was created for, so there is one task per cycle.
    """

    __tablename__ = "almanac_status"

    entry_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    next_date: Mapped[date] = mapped_column(Date)
    verified_on: Mapped[date] = mapped_column(Date)
    task_id: Mapped[str | None] = mapped_column(String(64))
    task_for: Mapped[date | None] = mapped_column(Date)


class RecipeRow(Base):
    """An own recipe for the meal planner; `ingredients` is a list of {name, qty, unit}."""

    __tablename__ = "recipe"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    servings: Mapped[int] = mapped_column(Integer)
    ingredients: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class MealPlanRow(Base):
    """The dinner of one date: a recipe, free text, or both (one row per date)."""

    __tablename__ = "meal_plan"
    __table_args__ = (
        CheckConstraint("recipe_id IS NOT NULL OR free_text IS NOT NULL", name="ck_meal_plan_set"),
    )

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    recipe_id: Mapped[int | None] = mapped_column(
        ForeignKey("recipe.id", ondelete="SET NULL"), index=True
    )
    free_text: Mapped[str | None] = mapped_column(Text)


class HubTaskRow(Base):
    """A Todoist task the hub made for an obligation key; state created, closed or snoozed."""

    __tablename__ = "hub_task"
    __table_args__ = (
        CheckConstraint("state IN ('created', 'closed', 'snoozed')", name="ck_hub_task_state"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)
    todoist_task_id: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16), default="created", server_default="created")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TapTagRow(Base):
    """An NFC tag: tapping its token URL logs an event or acknowledges a nudge key."""

    __tablename__ = "tap_tag"
    __table_args__ = (
        CheckConstraint("action_kind IN ('log', 'ack', 'timer')", name="ck_tap_tag_kind"),
        CheckConstraint("action_kind <> 'ack' OR ack_key IS NOT NULL", name="ck_tap_tag_ack_key"),
        CheckConstraint(
            "action_kind <> 'timer' OR (timer_minutes IS NOT NULL AND timer_minutes > 0)",
            name="ck_tap_tag_timer",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(200))
    action_kind: Mapped[str] = mapped_column(String(8))
    ack_key: Mapped[str | None] = mapped_column(String(100))
    timer_minutes: Mapped[int | None] = mapped_column(Integer)
    token_hash: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class TapEventRow(Base):
    """One tap; `undone_at` hides it without deleting it."""

    __tablename__ = "tap_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tap_tag.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContrarianPickRow(Base):
    """One row per month: the contrarian film pick, or a no-pick row (`tmdb_id` null) when
    nothing was available or the back-off skipped the month (see homeserver.contrarian_job)."""

    __tablename__ = "contrarian_pick"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    month: Mapped[str] = mapped_column(String(7), unique=True)  # "2026-12"
    tmdb_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(Integer)
    poster_path: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    available_on: Mapped[str] = mapped_column(String(16))  # jellyfin | streaming | none
    skip_reason: Mapped[str | None] = mapped_column(String(24))  # nothing_available | backoff
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verdict: Mapped[str | None] = mapped_column(String(16))  # loved | fine | not_for_me
    verdict_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "available_on IN ('jellyfin', 'streaming', 'none')",
            name="ck_contrarian_pick_available_on",
        ),
        CheckConstraint(
            "verdict IS NULL OR verdict IN ('loved', 'fine', 'not_for_me')",
            name="ck_contrarian_pick_verdict",
        ),
    )


class PlaceRow(Base):
    """A shop or place with its coordinate (detour price, #1553). `lat`/`lon` are null for a name
    Nominatim did not know; the miss is retried after 30 days (`geocoded_at`)."""

    __tablename__ = "place"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text)
    norm_name: Mapped[str] = mapped_column(String(128), unique=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(8))  # ynab | task | manual
    geocoded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("source IN ('ynab', 'task', 'manual')", name="ck_place_source"),
    )


class StockpileAddRow(Base):
    """A watchlist film the rainy-day stockpile added to Radarr (see rainy_stockpile_state.py).

    `added` rows can still be undone; `undone` ones were removed again; `kept` ones had already
    been downloaded when the undo came, so they stay.
    """

    __tablename__ = "stockpile_add"
    __table_args__ = (
        CheckConstraint("status IN ('added', 'undone', 'kept')", name="ck_stockpile_add_status"),
        Index("ix_stockpile_add_batch", "batch"),
        Index("ix_stockpile_add_tmdb", "tmdb_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    batch: Mapped[str] = mapped_column(String(32))
    tmdb_id: Mapped[int] = mapped_column(Integer)
    radarr_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    size_gb: Mapped[float] = mapped_column(Float, server_default="0")
    status: Mapped[str] = mapped_column(String(8), server_default="added")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HomeworkAnswerRow(Base):
    """A `lektie` task the homework desk has answered with a Todoist comment (see homework.py).

    The row is dropped again when the task loses its label, so relabelling re-queues it.
    """

    __tablename__ = "homework_answer"

    task_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    comment_id: Mapped[str] = mapped_column(String(32))


class StandingOrderVerdictRow(Base):
    """Latest nightly verdict of one standing-order promise (see homeserver.standing_orders_check).

    `since` is when the verdict last changed; `checked_at` the last night it was checked.
    """

    __tablename__ = "standing_order_verdict"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(200))
    next_fire_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    depends_on_source: Mapped[str | None] = mapped_column(String(64))
    verdict: Mapped[str] = mapped_column(String(32))
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MediaMarkRow(Base):
    """A Jellyfin title, or one season of it, marked for deletion; `removed_at` is set once its
    files are deleted. `season` is -1 for the whole title."""

    __tablename__ = "media_mark"

    item_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    season: Mapped[int] = mapped_column(Integer, primary_key=True, default=-1, server_default="-1")
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TripRow(Base):
    __tablename__ = "trip"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    destination: Mapped[str] = mapped_column(String(200))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    geo_state: Mapped[str | None] = mapped_column(String(20))  # found | not_found | None
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TripBookingRow(Base):
    __tablename__ = "trip_booking"

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trip.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(200))
    reference: Mapped[str | None] = mapped_column(String(100))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)


class TripPackItemRow(Base):
    __tablename__ = "trip_pack_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trip.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(200))
    packed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class UiLayoutRow(Base):
    """One saved page arrangement of the web app; the highest version is the current one."""

    __tablename__ = "ui_layout"

    version: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    base_version: Mapped[int | None] = mapped_column(Integer)  # what undo goes back to
    doc: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
