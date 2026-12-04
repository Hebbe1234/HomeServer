"""Wish log: one row per MCP tool call or search, with an outcome class and no arguments.

It answers "what did the owner ask for that the hub could not give": the row has the tool name,
whether it came back ok, empty, error or stale, and the duration. Only a search stores its
(normalised) term. Recording never raises and never makes the call wait for the database.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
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
