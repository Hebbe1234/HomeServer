from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session


def test_context_read_view_counts_only_hub_resources(session: Session) -> None:
    session.execute(text("DELETE FROM mcp_call"))
    for tool in ("hub://today", "hub://week", "get_today"):
        session.execute(
            text(
                "INSERT INTO mcp_call (at, principal_kind, token_name, tool, sensitivity, "
                "sources, rows, bytes, duration_ms, args_hash, ok) VALUES "
                "(:at, 'token', 'agent', :tool, 'personal', '[]', 1, 1, 1, 'h', true)"
            ),
            {"at": datetime(2026, 12, 20, 9, tzinfo=UTC), "tool": tool},
        )
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_context_read"))
    assert set(result.keys()) == {"at", "resource", "ok"}
    rows = session.execute(text("SELECT resource FROM grafana_context_read")).scalars().all()
    assert sorted(rows) == ["hub://today", "hub://week"]
