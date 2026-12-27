from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

DAY = date(2026, 12, 26)


def test_view_sums_card_events_per_day_across_devices_without_device_ids(
    session: Session,
) -> None:
    session.execute(text("DELETE FROM ui_event_daily"))
    for device, count in (("d1", 2), ("d2", 3)):
        session.execute(
            text(
                "INSERT INTO ui_event_daily (day, card_id, kind, device_id, count)"
                " VALUES (:day, 'person', 'view', :device, :count)"
            ),
            {"day": DAY, "device": device, "count": count},
        )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))

    result = session.execute(text("SELECT * FROM grafana_ui_card_day"))
    assert set(result.keys()) == {"day", "card_id", "kind", "events"}
    rows = result.all()
    assert [(r.day, r.card_id, r.kind, r.events) for r in rows] == [(DAY, "person", "view", 5)]
