import asyncio
import time
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

from homeserver.core.config import Settings
from homeserver.mcp.server import McpDeps, build_mcp
from homeserver.sources.base import Record, run_source
from homeserver.store import db
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


class SlowRepo:
    """Repository stand-in whose every call blocks its thread for a while."""

    def __init__(self) -> None:
        self.session = MagicMock()

    def upsert_record(self, record: Record) -> None:
        time.sleep(0.3)

    def mark_success(self, name: str, at: datetime) -> None:
        time.sleep(0.3)

    def get_status(self, name: str) -> None:
        time.sleep(0.3)

    def latest_record(self, *args: Any, **kwargs: Any) -> None:
        time.sleep(0.3)

    def record_mcp_call(self, *args: Any, **kwargs: Any) -> None:
        time.sleep(0.3)

    def list_field_fill(self, *args: Any, **kwargs: Any) -> list[Any]:
        time.sleep(0.3)
        return []


class OneSource:
    name = "one"
    interval_minutes = 5
    max_age_minutes = 15

    async def fetch(self) -> list[Record]:
        return [Record("one", "k", "1", {}, T0)]


async def ticks_while(work: Callable[[], Any]) -> int:
    ticks = 0
    stop = False

    async def ticker() -> None:
        nonlocal ticks
        while not stop:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    await work()
    stop = True
    await task
    return ticks


def test_make_engine_sets_connect_timeout(monkeypatch: Any) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(db, "create_engine", lambda url, **kw: captured.update(kw))
    db.make_engine("postgresql://u@h/db")
    assert captured["connect_args"]["connect_timeout"] > 0


async def test_run_source_does_not_block_the_event_loop() -> None:
    ticks = await ticks_while(lambda: run_source(OneSource(), SlowRepo(), FixedClock()))  # type: ignore[arg-type]
    assert ticks >= 20


async def test_mcp_tool_does_not_block_the_event_loop() -> None:
    @contextmanager
    def open_repo() -> Any:
        yield SlowRepo()

    settings = Settings(database_url="postgresql://u@h/db", home_lat=1, home_lon=1)
    mcp = build_mcp(
        McpDeps(settings, FixedClock(), lambda: [OneSource()], open_repo)  # type: ignore[arg-type]
    )

    async def call() -> Any:
        return await mcp.call_tool("source_status", {})

    assert await ticks_while(call) >= 20
