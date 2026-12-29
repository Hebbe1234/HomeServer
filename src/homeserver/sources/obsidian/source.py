"""Obsidian vault source: scans the read-only vault and keeps the notes searchable.

`fetch` scans the vault (a missing directory means idle, not failing). The database work runs in
`prune`, which the runner calls inside the run's own transaction: new and changed notes are
upserted into the `note` table and the search index (source `notes`), vanished and newly private
notes are removed from both, and an unchanged vault writes nothing. The stored Record carries
counts only, never note text.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.search.indexer import sync_notes
from homeserver.sources.base import Record
from homeserver.sources.obsidian.parser import Note
from homeserver.sources.obsidian.scanner import scan_vault
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

KIND_SCAN = "vault_scan"
SCAN_ID = "last"


class ObsidianSource:
    name = "obsidian"

    def __init__(
        self,
        directory: Path,
        folders: list[str],
        exclude: list[str],
        interval_minutes: int,
        max_age_minutes: int,
        tz: ZoneInfo,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._dir = directory
        self._folders = folders
        self._exclude = exclude
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._tz = tz
        self._now = now
        self._notes: list[Note] | None = None

    def _scan(self) -> list[Record]:
        self._notes = None
        if not self._dir.is_dir():
            return []
        self._notes = scan_vault(self._dir, self._folders, self._exclude)
        return [self._record({"notes": len(self._notes)})]

    def _record(self, payload: dict[str, int]) -> Record:
        return Record(self.name, KIND_SCAN, SCAN_ID, payload, self._now())

    async def fetch(self) -> list[Record]:
        return await asyncio.to_thread(self._scan)

    def prune(self, repo: Repository, records: list[Record]) -> None:
        """Runs in the run's transaction after the records are stored: sync notes and index."""
        notes, self._notes = self._notes, None
        if notes is None:  # idle: no vault to compare against, keep what is stored
            return
        counts = sync_notes(repo, notes, self._now(), self._tz)
        repo.upsert_record(
            self._record(
                {
                    "notes": len(notes),
                    "added": counts.added,
                    "changed": counts.changed,
                    "removed": counts.removed,
                    "unchanged": counts.unchanged,
                }
            )
        )
