from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.errata import record_claim
from tests.helpers import T0


def test_grafana_claim_view_hides_value_and_grader_key(session: Session) -> None:
    record_claim(session, "sky_tonight", date(2026, 12, 1), {"cloud": 80}, "secret-key", T0)
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    cols = session.execute(text("SELECT * FROM grafana_claim")).keys()
    assert set(cols) == {"kind", "subject_date", "made_at", "graded_at", "outcome", "detail"}
    assert session.execute(text("SELECT kind FROM grafana_claim")).scalars().all() == [
        "sky_tonight"
    ]
