from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session


def _load_views(session: Session) -> None:
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))


def test_backlog_index_view_has_kind_and_fate_but_no_text(session: Session) -> None:
    session.execute(text("DELETE FROM backlog_index"))
    for number, kind, state, title, reason in [
        (1, "idea", "open", "Secret idea title", None),
        (2, "idea", "rejected", "Rejected idea", "not_planned"),
        (3, "task", "built", "A built task", "completed"),
    ]:
        session.execute(
            text(
                "INSERT INTO backlog_index (number, kind, state, title, gist, state_reason, "
                "updated_at) VALUES (:n, :k, :s, :t, 'gist text', :r, :u)"
            ),
            {
                "n": number,
                "k": kind,
                "s": state,
                "t": title,
                "r": reason,
                "u": datetime(2026, 12, 20, tzinfo=UTC),
            },
        )
    _load_views(session)
    result = session.execute(text("SELECT * FROM grafana_backlog_index"))
    assert set(result.keys()) == {"kind", "state", "closed_at", "updated_at"}
    rows = session.execute(
        text("SELECT kind, state, count(*) AS n FROM grafana_backlog_index GROUP BY 1, 2")
    ).all()
    assert {(r.kind, r.state): r.n for r in rows} == {
        ("idea", "open"): 1,
        ("idea", "rejected"): 1,
        ("task", "built"): 1,
    }


def test_backlog_search_view_counts_only_search_backlog_calls(session: Session) -> None:
    session.execute(text("DELETE FROM mcp_call"))
    for tool in ("search_backlog", "search_backlog", "get_today"):
        session.execute(
            text(
                "INSERT INTO mcp_call (at, principal_kind, token_name, tool, sensitivity, "
                "sources, rows, bytes, duration_ms, args_hash, ok) VALUES "
                "(:at, 'token', 'agent', :tool, 'personal', '[]', 1, 1, 1, 'h', true)"
            ),
            {"at": datetime(2026, 12, 20, 9, tzinfo=UTC), "tool": tool},
        )
    _load_views(session)
    result = session.execute(text("SELECT * FROM grafana_backlog_search"))
    assert set(result.keys()) == {"at", "ok"}
    assert session.execute(text("SELECT count(*) FROM grafana_backlog_search")).scalar_one() == 2
