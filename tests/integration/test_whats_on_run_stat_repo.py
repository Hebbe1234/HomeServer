from datetime import timedelta

from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0


def test_run_stats_newest_first_and_pruned_per_adapter(session: Session) -> None:
    repo = Repository(session)
    for day in range(5):
        repo.add_whats_on_run_stat("a", T0 + timedelta(days=day), day, 1.0, 3.5, keep=3)
    repo.add_whats_on_run_stat("b", T0, 7, 0.5, None, keep=3)
    assert repo.whats_on_run_stats("a", 14) == [(4, 1.0, 3.5), (3, 1.0, 3.5), (2, 1.0, 3.5)]
    assert repo.whats_on_run_stats("a", 2) == [(4, 1.0, 3.5), (3, 1.0, 3.5)]
    assert repo.whats_on_run_stats("b", 14) == [(7, 0.5, None)]
    assert repo.whats_on_run_stats("none", 14) == []
