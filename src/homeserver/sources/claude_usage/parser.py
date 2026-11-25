"""Parse Claude Code session transcripts into hourly token-usage buckets.

Only counts, model, project, session id and timestamps are kept; prompt and
response text is never retained.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class UsageEntry:
    timestamp: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    key: str | None  # dedupe key: message id (+ request id); None if unknown


@dataclass(frozen=True, slots=True)
class UsageBucket:
    hour: datetime  # UTC, truncated to the hour
    model: str
    project: str
    session_id: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    message_count: int


def project_from_dirname(dirname: str) -> str:
    """`-home-claude-srv-HomeServer` -> `HomeServer` (last path component)."""
    parts = [p for p in dirname.split("-") if p]
    return parts[-1] if parts else "unknown"


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)


def parse_line(line: str) -> UsageEntry | None:
    """Return a usage entry for an assistant line with usage, else None."""
    line = line.strip()
    if not line:
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    if not isinstance(obj, dict) or obj.get("type") != "assistant":
        return None
    msg = obj.get("message")
    if not isinstance(msg, dict):
        return None
    usage = msg.get("usage")
    if not isinstance(usage, dict):
        return None
    ts = _parse_ts(obj.get("timestamp"))
    if ts is None:
        return None
    mid = msg.get("id")
    rid = obj.get("requestId")
    key: str | None = None
    if isinstance(mid, str) and mid:
        key = f"{mid}:{rid}" if isinstance(rid, str) and rid else mid
    model = msg.get("model")
    return UsageEntry(
        timestamp=ts,
        model=model if isinstance(model, str) and model else "unknown",
        input_tokens=_int(usage.get("input_tokens")),
        output_tokens=_int(usage.get("output_tokens")),
        cache_read_tokens=_int(usage.get("cache_read_input_tokens")),
        cache_write_tokens=_int(usage.get("cache_creation_input_tokens")),
        key=key,
    )


def parse_lines(lines: Iterable[str]) -> list[UsageEntry]:
    """Parse lines, counting each message key once."""
    seen: set[str] = set()
    out: list[UsageEntry] = []
    for line in lines:
        entry = parse_line(line)
        if entry is None:
            continue
        if entry.key is not None:
            if entry.key in seen:
                continue
            seen.add(entry.key)
        out.append(entry)
    return out


def aggregate_hourly(
    entries: Iterable[UsageEntry], *, project: str, session_id: str
) -> list[UsageBucket]:
    acc: dict[tuple[datetime, str], list[int]] = {}
    for e in entries:
        hour = e.timestamp.replace(minute=0, second=0, microsecond=0)
        s = acc.setdefault((hour, e.model), [0, 0, 0, 0, 0])
        s[0] += e.input_tokens
        s[1] += e.output_tokens
        s[2] += e.cache_read_tokens
        s[3] += e.cache_write_tokens
        s[4] += 1
    return [
        UsageBucket(hour, model, project, session_id, s[0], s[1], s[2], s[3], s[4])
        for (hour, model), s in sorted(acc.items())
    ]


def read_incremental(path: Path, offset: int) -> tuple[list[UsageBucket], int]:
    """Read new complete lines from `offset`; return buckets and the new offset.

    An incomplete trailing line is left unread. A file smaller than `offset`
    is re-read from the start. A missing file yields ([], 0).
    """
    try:
        size = path.stat().st_size
    except OSError:
        return [], 0
    if size < offset:
        offset = 0
    if size == offset:
        return [], offset
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read()
    end = data.rfind(b"\n")
    if end < 0:
        return [], offset
    chunk = data[: end + 1]
    entries = parse_lines(chunk.decode("utf-8", errors="replace").splitlines())
    buckets = aggregate_hourly(
        entries, project=project_from_dirname(path.parent.name), session_id=path.stem
    )
    return buckets, offset + len(chunk)
