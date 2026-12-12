from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import CompanyDayRow, CompanyWeekRow


def test_view_exposes_weekly_counts_and_no_hashes(session: Session) -> None:
    session.add(
        CompanyDayRow(
            day=date(2026, 12, 10),
            evening_with_company=True,
            shared_meals=1,
            visit_minutes=120,
            guest_hashes=["abc123"],
        )
    )
    session.add(
        CompanyWeekRow(
            week_start=date(2026, 12, 7),
            evenings_with_company=2,
            shared_meals=1,
            visit_hours=3.5,
            guest_devices=4,
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_company_week"))
    assert set(result.keys()) == {"week_start", "evenings_with_company", "shared_meals"}
    assert [(r.evenings_with_company, r.shared_meals) for r in result] == [(2, 1)]
