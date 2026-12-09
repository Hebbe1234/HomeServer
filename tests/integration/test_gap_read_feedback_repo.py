from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0


def test_skip_hides_until_exactly_30_days(session: Session) -> None:
    repo = Repository(session)
    repo.record_gap_read_feedback("7", "skip", T0)
    assert repo.gap_read_hidden(T0) == {"7"}
    assert repo.gap_read_hidden(T0 + timedelta(days=30, seconds=-1)) == {"7"}
    assert repo.gap_read_hidden(T0 + timedelta(days=30)) == set()


def test_repeat_skip_keeps_first_time_and_read_wins(session: Session) -> None:
    repo = Repository(session)
    repo.record_gap_read_feedback("7", "skip", T0)
    repo.record_gap_read_feedback("7", "skip", T0 + timedelta(days=20))
    assert repo.gap_read_hidden(T0 + timedelta(days=30)) == set()
    repo.record_gap_read_feedback("7", "read", T0 + timedelta(days=31))
    repo.record_gap_read_feedback("7", "skip", T0 + timedelta(days=32))
    assert repo.gap_read_hidden(T0 + timedelta(days=900)) == {"7"}


def test_unknown_action_is_rejected(session: Session) -> None:
    with pytest.raises(ValueError):
        Repository(session).record_gap_read_feedback("7", "meh", T0)
