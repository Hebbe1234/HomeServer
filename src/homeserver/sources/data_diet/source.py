import asyncio
from collections.abc import Callable
from typing import Any

from sqlalchemy import text

from homeserver.core.clock import Clock
from homeserver.sources.base import Record
from homeserver.sources.data_diet.backup_log import BackupSample, read_backup_log
from homeserver.store.db import OpenRepo

DB_SIZE_KIND = "db_size_sample"
SOURCE_SIZE_KIND = "records_source_sample"
BACKUP_KIND = "backup_size_sample"

# Tables that belong to one source or feature (the rest, and `records`, are shared).
TABLE_SOURCES = {
    "network_device_label": "network",
    "whats_on_run_stat": "whats_on",
    "archive_item": "instapaper",
    "person": "birthdays",
    "gift_idea": "birthdays",
    "goal": "goals",
    "goal_entry": "goals",
    "mcp_call": "mcp_exposure",
    "mcp_call_daily": "mcp_exposure",
    "mcp_pair_first_seen": "mcp_exposure",
    "auth_event": "auth",
    "auth_session": "auth",
    "api_token": "auth",
    "search_index": "search",
    "quest": "quest",
    "welfare_state": "welfare",
    "ui_event_daily": "ui_engagement",
    "ui_card_retired": "ui_engagement",
    "capture": "capture",
    "source_run": "run_log",
    "tripwire": "tripwires",
    "tripwire_sample": "tripwires",
    "holiday_year": "daykind",
    "claim": "errata",
    "field_fill": "field_fill",
    "novelty_snapshot": "novelty",
    "edition_snapshot": "edition",
    "wish_event": "wish_log",
    "taste_decision": "taste",
    "cooling_item": "cooling_off",
    "purchase_verdict": "worth_it",
    "fact_confirmation": "facts",
    "climate_daily": "climate",
    "gap_read_feedback": "gap_reads",
}

TABLE_SQL = text(
    """
    SELECT c.relname AS name,
           pg_total_relation_size(c.oid) AS total_bytes,
           pg_relation_size(c.oid) AS table_bytes,
           pg_indexes_size(c.oid) AS index_bytes,
           s.n_live_tup AS live_rows,
           s.n_dead_tup AS dead_rows
    FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid
    ORDER BY c.relname
    """
)
SOURCE_SQL = text(
    "SELECT source, count(*) AS rows, coalesce(sum(pg_column_size(payload)), 0) AS payload_bytes "
    "FROM records GROUP BY source ORDER BY source"
)

BackupReader = Callable[[], list[BackupSample]]


class DataDietSource:
    """Weekly table sizes (counts and bytes only) and the size/duration of each nightly dump.

    One `db_size_sample` per table and day (a second run the same day replaces it), one
    `records_source_sample` per source inside the shared records table, and one
    `backup_size_sample` per line of the log deploy/backup.sh keeps. No log is not an error.
    """

    name = "data_diet"
    replayable = False  # sizes are only observable now

    def __init__(
        self,
        open_repo: OpenRepo,
        clock: Clock,
        backup_dir: str | None,
        interval_minutes: int,
        max_age_minutes: int,
        read_backups: BackupReader | None = None,
    ) -> None:
        self._open_repo = open_repo
        self._clock = clock
        self._read_backups = read_backups or (lambda: read_backup_log(backup_dir))
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    def _collect(self) -> list[Record]:
        at = self._clock.now()
        day = at.date().isoformat()
        records: list[Record] = []
        with self._open_repo() as repo:
            tables = repo.session.execute(TABLE_SQL).mappings().all()
            sources = repo.session.execute(SOURCE_SQL).mappings().all()
        for t in tables:
            name = str(t["name"])
            payload: dict[str, Any] = {
                "table": name,
                "source": TABLE_SOURCES.get(name),
                "total_bytes": int(t["total_bytes"]),
                "table_bytes": int(t["table_bytes"]),
                "index_bytes": int(t["index_bytes"]),
                "live_rows": int(t["live_rows"]),
                "dead_rows": int(t["dead_rows"]),
                "day": day,
            }
            records.append(Record(self.name, DB_SIZE_KIND, f"{name}|{day}", payload, at))
        for s in sources:
            src = str(s["source"])
            payload = {
                "source": src,
                "rows": int(s["rows"]),
                "payload_bytes": int(s["payload_bytes"]),
                "day": day,
            }
            records.append(Record(self.name, SOURCE_SIZE_KIND, f"{src}|{day}", payload, at))
        for b in self._read_backups():
            payload = {
                "dump_bytes": b.dump_bytes,
                "seconds": b.seconds,
                "archive_bytes": b.archive_bytes,
            }
            records.append(Record(self.name, BACKUP_KIND, b.at.isoformat(), payload, b.at))
        return records

    async def fetch(self) -> list[Record]:
        return await asyncio.to_thread(self._collect)
