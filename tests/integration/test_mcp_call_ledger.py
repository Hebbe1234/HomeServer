from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.store.models import McpCallRow
from tests.integration.test_mcp import app, clock, connect, settings, source  # noqa: F401


async def test_a_tool_call_writes_one_metadata_row(app: FastAPI, session: Session) -> None:  # noqa: F811
    async with connect(app) as client:
        await client.call_tool("source_status", {})
    [row] = session.scalars(select(McpCallRow)).all()
    assert row.tool == "source_status"
    assert row.sensitivity == "public"
    assert row.ok is True
    assert row.rows == 1
    assert row.bytes > 0
    assert row.duration_ms >= 0
    assert len(row.args_hash) == 64
    assert row.token_name == "unknown"  # noqa: S105


async def test_error_call_writes_one_row_and_no_free_text(
    app: FastAPI,  # noqa: F811
    session: Session,
) -> None:
    async with connect(app) as client:
        await client.call_tool("search", {"q": "my secret words"})
        bad = await client.call_tool("cancel_tripwire", {"tripwire_id": 424242})
    assert bad.is_error
    rows = session.scalars(select(McpCallRow).order_by(McpCallRow.id)).all()
    assert [r.tool for r in rows] == ["search", "cancel_tripwire"]
    assert rows[1].ok is False
    assert "secret" not in repr([vars(r) for r in rows]).replace("_sa_instance_state", "")
