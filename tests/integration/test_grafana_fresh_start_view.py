from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import FreshStartOfferRow

NOW = datetime.now(UTC)


def _offer(
    item_id: str,
    status: str,
    created: datetime,
    resolved: datetime | None = None,
    name: str = "Run twice a week",
) -> FreshStartOfferRow:
    return FreshStartOfferRow(
        item_kind="goal",
        item_id=item_id,
        item_name=name,
        days=20,
        restart_target=1.0,
        landmark_kind="month",
        landmark_date=date(2026, 1, 1) + timedelta(days=(created - NOW).days % 300),
        landmark_label="New month",
        status=status,
        created_at=created,
        resolved_at=resolved,
    )


def test_fresh_start_view_exposes_counts_without_names(session: Session) -> None:
    session.execute(text("DELETE FROM fresh_start_offer"))
    old = NOW - timedelta(days=60)
    session.add_all(
        [
            # restarted long ago and never offered again: still alive
            _offer("alive", "restarted", old, old),
            # restarted long ago, lapsed again within 4 weeks: not alive
            _offer("lapsed", "restarted", old, old),
            _offer("lapsed", "offered", old + timedelta(days=10)),
            # restarted a week ago: too young to judge
            _offer("young", "restarted", NOW - timedelta(days=7), NOW - timedelta(days=7)),
            _offer("gone", "dropped", old, old),
            _offer("open", "offered", NOW),
        ]
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))

    result = session.execute(text("SELECT * FROM grafana_fresh_start_offer"))
    assert set(result.keys()) == {
        "item_kind",
        "landmark_kind",
        "status",
        "observed_at",
        "resolved_at",
        "alive_after_4w",
    }
    rows = result.all()
    assert len(rows) == 6
    assert "Run twice" not in str(rows) and "alive" not in str(rows).replace("alive_after", "")
    by_status = [(r.status, r.alive_after_4w) for r in rows]
    assert by_status.count(("restarted", True)) == 1  # "alive"
    assert by_status.count(("restarted", False)) == 1  # "lapsed"
    assert by_status.count(("restarted", None)) == 1  # "young"
    assert all(a is None for s, a in by_status if s != "restarted")
