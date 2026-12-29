"""The engine room: one feed of what the hub itself did (source runs, MCP calls, agent runs and
merges). Only counts, durations and outcome words reach the output, never titles, arguments or
result bodies."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

DEFAULT_LIMIT = 40
MAX_LIMIT = 200


@dataclass(frozen=True)
class SourceRunIn:
    id: int
    at: datetime
    source: str
    ok: bool
    records: int
    backfill: bool = False


@dataclass(frozen=True)
class McpCallIn:
    id: int
    at: datetime
    tool: str
    token_name: str
    rows: int
    duration_ms: int
    ok: bool


@dataclass(frozen=True)
class AgentRunIn:
    key: str
    at: datetime
    agent: str
    end: datetime | None
    exit_code: int | None


@dataclass(frozen=True)
class AgentSkipIn:
    key: str
    at: datetime
    agent: str
    reason_class: str


@dataclass(frozen=True)
class ShipIn:
    kind: str
    number: int
    at: datetime


_SHIP_LABELS = {
    "merged_pr": "PR merged",
    "closed_issue": "issue closed",
    "created_issue": "issue created",
}


def clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    return max(1, min(limit, MAX_LIMIT))


def _event_id(at: datetime, kind: str, key: str) -> str:
    # Zero-padded microseconds first, so plain string order is time order.
    micros = int(at.timestamp() * 1_000_000)
    return f"{micros:018d}.{kind}.{key}"


def _event(at: datetime, kind: str, key: str, label: str, detail: str, ok: bool) -> dict[str, Any]:
    return {
        "id": _event_id(at, kind, key),
        "at": at,
        "kind": kind,
        "label": label,
        "detail": detail,
        "ok": ok,
    }


def _secs(seconds: float) -> str:
    return f"{seconds:.1f} s"


def engine_events(
    source_runs: list[SourceRunIn],
    mcp_calls: list[McpCallIn],
    agent_runs: list[AgentRunIn],
    agent_skips: list[AgentSkipIn],
    ship_events: list[ShipIn],
    before: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """The union of all five inputs, newest first; `before` is an event id from an earlier page."""
    out: list[dict[str, Any]] = []
    for s in source_runs:
        word = "backfill" if s.backfill else "run"
        detail = f"{s.records} records" if s.ok else f"failed, {s.records} records"
        out.append(_event(s.at, "source_run", str(s.id), s.source, f"{word}: {detail}", s.ok))
    for m in mcp_calls:
        detail = f"{m.token_name}, {m.rows} rows, {_secs(m.duration_ms / 1000)}"
        out.append(_event(m.at, "mcp_call", str(m.id), m.tool, detail, m.ok))
    for a in agent_runs:
        if a.end is None:
            detail, ok = "running", True
        else:
            ok = a.exit_code == 0
            outcome = "ok" if ok else f"exit {a.exit_code}"
            detail = f"{outcome}, {_secs((a.end - a.at).total_seconds())}"
        out.append(_event(a.at, "agent_run", a.key, a.agent, detail, ok))
    for k in agent_skips:
        out.append(_event(k.at, "agent_skip", k.key, k.agent, f"skipped: {k.reason_class}", True))
    for e in ship_events:
        key = f"{e.kind}.{e.number}"
        out.append(
            _event(e.at, "ship", key, f"{_SHIP_LABELS.get(e.kind, e.kind)} #{e.number}", "", True)
        )
    out.sort(key=lambda e: e["id"], reverse=True)
    if before is not None:
        out = [e for e in out if e["id"] < before]
    return out[: clamp_limit(limit)]


@dataclass(frozen=True)
class LampIn:
    name: str
    interval_minutes: int
    manual: bool
    last_success: datetime | None
    last_attempt: datetime | None
    last_error: str | None
    stale: bool


def lamp_state(s: LampIn) -> str:
    """failing (the last attempt errored) beats stale; never tried is idle; otherwise up."""
    if s.last_error is not None:
        return "failing"
    if s.last_attempt is None and s.last_success is None:
        return "idle"
    return "stale" if s.stale else "up"


def next_run(sources: list[LampIn], now: datetime) -> dict[str, Any] | None:
    """The earliest due fetch among the fetching sources; one never run, or overdue, is due now."""
    best: tuple[datetime, str] | None = None
    for s in sources:
        if s.manual:
            continue
        due = now
        if s.last_attempt is not None:
            due = max(now, s.last_attempt + timedelta(minutes=s.interval_minutes))
        if best is None or (due, s.name) < best:
            best = (due, s.name)
    return None if best is None else {"source": best[1], "at": best[0]}


def vitals(metrics: dict[str, Any] | None) -> dict[str, float | None] | None:
    """Disk free (GB), memory used (%) and 1-minute load from the server-health metrics."""
    if not metrics:
        return None
    disks = metrics.get("disks") or []
    free = next((d.get("free_bytes") for d in disks if d.get("free_bytes") is not None), None)
    mem = metrics.get("memory") or {}
    total, avail = mem.get("total_bytes"), mem.get("available_bytes")
    used_pct = (total - avail) / total * 100 if total and avail is not None else None
    load1 = (metrics.get("load") or {}).get("load1")
    return {
        "disk_free_gb": round(free / 1e9, 1) if free is not None else None,
        "mem_used_pct": round(used_pct, 1) if used_pct is not None else None,
        "load1": load1,
    }
