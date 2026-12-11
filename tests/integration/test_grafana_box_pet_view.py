from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import BoxPetDayRow


def test_view_exposes_day_mood_and_healthy_only(session: Session) -> None:
    session.add(BoxPetDayRow(day=date(2026, 12, 10), mood="happy", cause=None, healthy=True))
    session.add(
        BoxPetDayRow(
            day=date(2026, 12, 11), mood="hungry", cause="hungry: backup 3 days old", healthy=False
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_box_pet_day ORDER BY day"))
    assert set(result.keys()) == {"day", "mood", "healthy"}
    assert [(r.mood, r.healthy) for r in result] == [("happy", True), ("hungry", False)]


def test_streak_panel_query_counts_consecutive_healthy_days(session: Session) -> None:
    flags = {1: True, 2: True, 3: False, 4: True, 6: True, 7: True, 8: True}  # day 5 has no row
    for d, ok in flags.items():
        session.add(
            BoxPetDayRow(
                day=date(2026, 12, d), mood="happy" if ok else "dirty", cause=None, healthy=ok
            )
        )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    sql = (
        "SELECT day, CASE WHEN healthy THEN row_number() OVER (PARTITION BY healthy, grp "
        "ORDER BY day) ELSE 0 END AS streak FROM (SELECT day, healthy, day - (row_number() OVER "
        "(PARTITION BY healthy ORDER BY day))::int AS grp FROM grafana_box_pet_day) AS runs "
        "ORDER BY 1"
    )
    assert [r.streak for r in session.execute(text(sql))] == [1, 2, 0, 1, 1, 2, 3]
