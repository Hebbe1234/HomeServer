from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.field_warnings import MAX_WARNINGS, FieldWarning, get_field_warnings
from homeserver.store.models import FieldFillRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 4)


def _settings() -> Settings:
    return Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)


def _history(session: Session, source: str, name: str, bad_days: int, total: int = 100) -> None:
    """30 good days (97% filled) followed by `bad_days` empty days up to yesterday."""
    for back in range(1, 31 + bad_days):
        filled = 0 if back <= bad_days else round(total * 0.97)
        session.add(
            FieldFillRow(
                source=source,
                field=name,
                day=TODAY - timedelta(days=back),
                filled=filled,
                total=total,
            )
        )
    session.flush()


def test_text_matches_the_issue_example() -> None:
    assert FieldWarning("garmin", "resting_hr", 3, 0.97).text == (
        "garmin: resting_hr empty for 3 days, was 97% filled"
    )


def test_degraded_field_warns(session: Session) -> None:
    _history(session, "garmin", "resting_hr", 3)
    _history(session, "garmin", "steps", 0)
    [w] = get_field_warnings(Repository(session), _settings(), FixedClock(NOW))
    assert (w.source, w.field, w.days) == ("garmin", "resting_hr", 3)
    assert round(w.baseline, 2) == 0.97


def test_healthy_gives_nothing(session: Session) -> None:
    _history(session, "garmin", "resting_hr", 0)
    assert get_field_warnings(Repository(session), _settings(), FixedClock(NOW)) == []


def test_money_source_alerts_after_two_days(session: Session) -> None:
    _history(session, "ynab", "left_to_spend", 2)
    _history(session, "garmin", "resting_hr", 2)
    found = get_field_warnings(Repository(session), _settings(), FixedClock(NOW))
    assert [(w.source, w.days) for w in found] == [("ynab", 2)]


def test_output_is_bounded(session: Session) -> None:
    for i in range(MAX_WARNINGS + 5):
        _history(session, "garmin", f"f{i:02d}", 3)
    found = get_field_warnings(Repository(session), _settings(), FixedClock(NOW))
    assert len(found) == MAX_WARNINGS
