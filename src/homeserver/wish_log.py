"""Wish log: one row per MCP tool call or search, with an outcome class and no arguments.

It answers "what did the owner ask for that the hub could not give": the row has the tool name,
whether it came back ok, empty, error or stale, and the duration. Only a search stores its
(normalised) term. Recording never raises and never makes the call wait for the database.
"""

import asyncio
import logging
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from homeserver.core.clock import Clock
from homeserver.store.db import OpenRepo

log = logging.getLogger(__name__)

Outcome = Literal["ok", "empty", "error", "stale"]
Kind = Literal["tool", "search"]

MAX_TERM_LENGTH = 80
_NO_DATA = "no data"


def normalise_term(term: str | None) -> str | None:
    """Lower-cased, whitespace-collapsed, capped search words; None when blank."""
    if not term:
        return None
    words = " ".join(term.lower().split())[:MAX_TERM_LENGTH].strip()
    return words or None


def classify(result: Any, *, error: bool = False) -> Outcome:
    """Outcome class of a tool result: error (raised or `ok: false`), empty (nothing / 'no data'),
    stale (top-level `stale: true`) or ok."""
    if error:
        return "error"
    if isinstance(result, dict) and set(result) == {"result"}:
        result = result["result"]  # list-returning tools are wrapped by the MCP layer
    if isinstance(result, dict):
        if result.get("ok") is False:
            return "error"
        if not result:
            return "empty"
        if result.get("available") is False or result.get("total") == 0:
            return "empty"
        if any(
            isinstance(result.get(k), str) and _NO_DATA in str(result[k]).lower()
            for k in ("reason", "status", "message")
        ):
            return "empty"
        if result.get("stale") is True:
            return "stale"
        return "ok"
    if result is None or result == "" or (isinstance(result, list | tuple) and not result):
        return "empty"
    return "ok"


WINDOW_DAYS = 7
BROKEN_DAYS = 14
MIN_GAPS = 2
_GAP_OUTCOMES = ("empty", "error", "stale")
_OUTCOMES = ("ok", "empty", "error", "stale")


@dataclass(frozen=True)
class WishRow:
    ts: datetime
    kind: str
    name: str
    outcome: str
    term: str | None = None


def build_wish_log(rows: list[WishRow], now: datetime) -> dict[str, Any]:
    """Weekly wish-log view. Last 7 days grouped by (kind, name), a search by its term, with a
    count per outcome. `gaps` lists groups with at least 2 empty/error/stale calls, most gaps
    first (ties: more errors, then kind and name). `silently_broken` lists tools whose every
    call in the last 14 days was empty or error and whose calls span at least 13 of those days,
    so the flag never appears before two weeks of evidence."""
    week_start = now - timedelta(days=WINDOW_DAYS)
    groups: dict[tuple[str, str], Counter[str]] = {}
    last_gap: dict[tuple[str, str], datetime] = {}
    for row in rows:
        if row.ts < week_start or row.ts > now:
            continue
        name = (row.term or row.name) if row.kind == "search" else row.name
        key = (row.kind, name)
        groups.setdefault(key, Counter())[row.outcome] += 1
        if row.outcome in _GAP_OUTCOMES and row.ts > last_gap.get(key, row.ts - timedelta(1)):
            last_gap[key] = row.ts
    ranked: list[tuple[int, int, str, str, dict[str, int]]] = []
    for (kind, name), counter in groups.items():
        gaps = sum(counter[o] for o in _GAP_OUTCOMES)
        if gaps >= MIN_GAPS:
            ranked.append((gaps, counter["error"], kind, name, {o: counter[o] for o in _OUTCOMES}))
    ranked.sort(key=lambda r: (-r[0], -r[1], r[2], r[3]))
    gaps_out = [
        {
            "kind": kind,
            "name": name,
            "gaps": gaps,
            "last_seen": last_gap[(kind, name)].isoformat(),
            "counts": counts,
        }
        for gaps, _errors, kind, name, counts in ranked
    ]

    fortnight_start = now - timedelta(days=BROKEN_DAYS)
    tools: dict[str, list[WishRow]] = {}
    for row in rows:
        if row.kind == "tool" and fortnight_start <= row.ts <= now:
            tools.setdefault(row.name, []).append(row)
    broken = [
        {"name": name, "calls": len(calls), "since": min(r.ts for r in calls).isoformat()}
        for name, calls in sorted(tools.items())
        if all(r.outcome in ("empty", "error") for r in calls)
        and min(r.ts for r in calls) <= now - timedelta(days=BROKEN_DAYS - 1)
    ]
    return {"window_days": WINDOW_DAYS, "gaps": gaps_out, "silently_broken": broken}


def review_line(wish: dict[str, Any], top: int = 3) -> str | None:
    """Weekly-review row: the top gaps with counts and any silently broken tool; None if none."""
    parts = [
        f"{g['name']} ({g['gaps']})"
        if g["kind"] != "search"
        else f"search '{g['name']}' ({g['gaps']})"
        for g in wish["gaps"][:top]
    ]
    text = ", ".join(parts)
    if wish["silently_broken"]:
        broken = "silently broken: " + ", ".join(b["name"] for b in wish["silently_broken"])
        text = f"{text}; {broken}" if text else broken
    return f"Asked but missing: {text}" if text else None


def load_wish_log(repo: Any, now: datetime) -> dict[str, Any]:
    """`build_wish_log` over the stored rows of the last 14 days."""
    rows = [
        WishRow(r.ts, r.kind, r.name, r.outcome, r.term)
        for r in repo.wish_events_since(now - timedelta(days=BROKEN_DAYS))
    ]
    return build_wish_log(rows, now)


class WishLog:
    def __init__(self, open_repo: OpenRepo, clock: Clock, retention_days: int) -> None:
        self._open_repo = open_repo
        self._clock = clock
        self.retention_days = retention_days
        self._pending: set[asyncio.Task[None]] = set()

    def record(
        self,
        kind: Kind,
        name: str,
        outcome: Outcome,
        duration_ms: int,
        term: str | None = None,
    ) -> None:
        """Insert one row. Swallows every failure."""
        try:
            with self._open_repo() as repo:
                repo.add_wish_event(
                    self._clock.now(), kind, name[:64], outcome, duration_ms, normalise_term(term)
                )
                repo.session.commit()
        except Exception:
            log.warning("wish log: could not record %s %s", kind, name, exc_info=True)

    def record_in_background(
        self, kind: Kind, name: str, outcome: Outcome, duration_ms: int, term: str | None = None
    ) -> None:
        """Like record, but off the event loop and not awaited by the caller."""
        task = asyncio.ensure_future(
            asyncio.to_thread(self.record, kind, name, outcome, duration_ms, term)
        )
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def drain(self) -> None:
        """Wait for background inserts (used by tests and at shutdown)."""
        if self._pending:
            await asyncio.gather(*self._pending, return_exceptions=True)

    def purge(self) -> int:
        with self._open_repo() as repo:
            deleted = repo.prune_wish_events(
                self._clock.now() - timedelta(days=self.retention_days)
            )
            repo.session.commit()
            return deleted

    def purge_job(self) -> Callable[[], Awaitable[None]]:
        async def job() -> None:
            await asyncio.to_thread(self.purge)

        return job


def install_mcp_recording(mcp: Any, wish_log: WishLog) -> None:
    """Wrap `mcp.call_tool` so every tool call leaves one wish row. The search tool is stored
    as kind `search` with its normalised term; no other argument is ever stored."""
    inner = mcp.call_tool

    async def call_tool(name: str, arguments: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            result = await inner(name, arguments, *args, **kwargs)
        except BaseException:
            _record(name, arguments, "error", started)
            raise
        # The MCP layer turns a tool exception into an isError result in some versions.
        if getattr(result, "is_error", False) or getattr(result, "isError", False):
            outcome: Outcome = "error"
        else:
            payload = getattr(result, "structured_content", None)
            if payload is None:
                payload = getattr(result, "structuredContent", None)
            outcome = classify(payload)
        _record(name, arguments, outcome, started)
        return result

    def _record(name: str, arguments: dict[str, Any], outcome: Outcome, started: float) -> None:
        try:
            ms = int((time.perf_counter() - started) * 1000)
            if name == "search":
                query = arguments.get("query")
                wish_log.record_in_background(
                    "search", "search", outcome, ms, query if isinstance(query, str) else None
                )
            else:
                wish_log.record_in_background("tool", name, outcome, ms)
        except Exception:
            log.warning("wish log: could not schedule %s", name, exc_info=True)

    mcp.call_tool = call_tool
