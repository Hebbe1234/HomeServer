import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homeserver.sources.base import Record
from homeserver.sources.claude_usage.parser import UsageBucket, read_incremental

USAGE_KIND = "usage_hour"
OFFSET_KIND = "usage_offset"
COUNT_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "message_count",
)


@dataclass(frozen=True)
class Stored:
    """What earlier runs stored: byte offsets per transcript file and the hourly payloads."""

    offsets: dict[str, int] = field(default_factory=dict)
    hours: dict[str, dict[str, Any]] = field(default_factory=dict)


StateReader = Callable[[], Stored]


def usage_external_id(hour: datetime, model: str, project: str) -> str:
    return f"{hour.strftime('%Y-%m-%dT%H')}|{model}|{project}"


class ClaudeUsageSource:
    """Hourly token usage per (model, project), read incrementally from Claude Code transcripts.

    Each run reads only the lines added since the remembered offsets and adds them to the stored
    hourly totals. Totals and offsets are saved in the runner's one transaction, so a failed run
    re-reads the same lines and a successful one never counts them twice.
    """

    name = "claude_usage"

    def __init__(
        self,
        directory: Path,
        read_state: StateReader,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._dir = directory
        self._read_state = read_state
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    def _scan(self) -> list[Record]:
        if not self._dir.is_dir():
            raise FileNotFoundError(f"claude usage directory not found: {self._dir}")
        state = self._read_state()
        observed_at = self._now()
        added: dict[str, UsageBucket] = {}
        new_offsets: dict[str, int] = {}
        for path in sorted(self._dir.rglob("*.jsonl")):
            rel = path.relative_to(self._dir).as_posix()
            old = state.offsets.get(rel, 0)
            buckets, offset = read_incremental(path, old)
            if offset != old:
                new_offsets[rel] = offset
            for b in buckets:
                key = usage_external_id(b.hour, b.model, b.project)
                prev = added.get(key)
                added[key] = b if prev is None else _merge(prev, b)
        records: list[Record] = []
        for key, b in added.items():
            payload = dict(state.hours.get(key) or {})
            payload.update(hour=b.hour.isoformat(), model=b.model, project=b.project)
            for name in COUNT_FIELDS:
                payload[name] = int(payload.get(name, 0)) + getattr(b, name)
            records.append(Record(self.name, USAGE_KIND, key, payload, b.hour))
        for rel, offset in new_offsets.items():
            records.append(Record(self.name, OFFSET_KIND, rel, {"offset": offset}, observed_at))
        return records

    async def fetch(self) -> list[Record]:
        return await asyncio.to_thread(self._scan)


def _merge(a: UsageBucket, b: UsageBucket) -> UsageBucket:
    return UsageBucket(
        a.hour,
        a.model,
        a.project,
        a.session_id,
        a.input_tokens + b.input_tokens,
        a.output_tokens + b.output_tokens,
        a.cache_read_tokens + b.cache_read_tokens,
        a.cache_write_tokens + b.cache_write_tokens,
        a.message_count + b.message_count,
    )
