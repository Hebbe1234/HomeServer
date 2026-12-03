from datetime import timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from homeserver.tripwires import PredicateError, create_tripwire
from tests.helpers import T0
from tests.integration.conftest import REPO_ROOT

PRED = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 13.5}


def test_create_persists_normalised_predicate(session: Session) -> None:
    repo = Repository(session)
    t = create_tripwire(repo, " petrol cheap ", PRED | {"threshold": 13, "for_hours": 2}, True, T0)
    assert (t.text, t.source, t.rearm, t.fired_at, t.cancelled_at) == (
        "petrol cheap",
        "fuel",
        True,
        None,
        None,
    )
    assert t.predicate["threshold"] == 13.0 and t.predicate["for_hours"] == 2.0
    assert repo.list_tripwires("open") == [t]


def test_invalid_is_rejected_and_not_stored(session: Session) -> None:
    repo = Repository(session)
    with pytest.raises(PredicateError, match="allowed fields"):
        create_tripwire(repo, "x", PRED | {"field": "nope"}, False, T0)
    with pytest.raises(PredicateError, match="text"):
        create_tripwire(repo, "  ", PRED, False, T0)
    assert repo.list_tripwires("open") == []


def test_cancel_removes_from_lists_and_is_idempotent_false(session: Session) -> None:
    repo = Repository(session)
    t = create_tripwire(repo, "a", PRED, False, T0)
    assert repo.cancel_tripwire(t.id, T0) is True
    assert repo.cancel_tripwire(t.id, T0) is False
    assert repo.cancel_tripwire(9999, T0) is False
    assert repo.list_tripwires("open") == []
    assert repo.list_tripwires("fired") == []


def test_open_and_fired_lists(session: Session) -> None:
    from sqlalchemy import update

    from homeserver.store.models import TripwireRow

    repo = Repository(session)
    once = create_tripwire(repo, "once", PRED, False, T0)
    again = create_tripwire(repo, "again", PRED, True, T0)
    waiting = create_tripwire(repo, "waiting", PRED, False, T0)
    session.execute(
        update(TripwireRow).where(TripwireRow.id.in_([once.id, again.id])).values(fired_at=T0)
    )
    assert [t.id for t in repo.list_tripwires("fired")] == [once.id, again.id]
    # a fired one-shot is done; a fired re-arming one stays open
    assert [t.id for t in repo.list_tripwires("open")] == [again.id, waiting.id]
    with pytest.raises(ValueError):
        repo.list_tripwires("bogus")


def test_migration_creates_and_drops_tripwire(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert "tripwire" in inspect(engine).get_table_names()
    try:
        command.downgrade(config, "0019")
        assert "tripwire" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "tripwire" in inspect(engine).get_table_names()


def test_unshown_until_marked_and_again_after_a_new_firing(session: Session) -> None:
    repo = Repository(session)
    t = create_tripwire(repo, "a", PRED, True, T0)
    assert repo.list_unshown_tripwires() == []
    assert repo.mark_tripwire_shown(t.id, T0) is False  # not fired yet
    repo.fire_tripwire(t.id, T0, 13.0, timedelta(hours=24))
    assert [x.id for x in repo.list_unshown_tripwires()] == [t.id]
    assert repo.mark_tripwire_shown(t.id, T0 + timedelta(hours=1)) is True
    assert repo.list_unshown_tripwires() == []
    repo.fire_tripwire(t.id, T0 + timedelta(hours=30), 12.0, timedelta(hours=24))
    assert [x.id for x in repo.list_unshown_tripwires()] == [t.id]
    repo.cancel_tripwire(t.id, T0 + timedelta(hours=31))
    assert repo.list_unshown_tripwires() == []
