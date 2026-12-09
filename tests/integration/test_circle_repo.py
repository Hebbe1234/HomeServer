import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0
from tests.integration.conftest import REPO_ROOT


def test_add_update_delete_and_clean_aliases(session: Session) -> None:
    repo = Repository(session)
    p = repo.add_circle_person(" Pia ", aliases=["Pi", " pi ", ""], target_gap_days=30)
    assert (p.name, p.aliases, p.muted, p.target_gap_days) == ("Pia", ("Pi",), False, 30)
    changed = repo.update_circle_person(p.id, muted=True, target_gap_days=None)
    assert changed is not None and changed.muted and changed.target_gap_days is None
    assert changed.aliases == ("Pi",)  # untouched fields stay
    assert [c.id for c in repo.list_circle_people()] == [p.id]
    assert repo.delete_circle_person(p.id) is True
    assert repo.delete_circle_person(p.id) is False
    assert repo.update_circle_person(p.id, muted=True) is None


def test_validation_and_one_override_per_birthday_person(session: Session) -> None:
    repo = Repository(session)
    bid = repo.add_person("Mette", 5, 17, None, None, T0).id
    repo.add_circle_person("Mette", birthday_id=bid)
    with pytest.raises(ValueError):
        repo.add_circle_person("Mette", birthday_id=bid)
    with pytest.raises(ValueError):
        repo.add_circle_person("  ")
    with pytest.raises(ValueError):
        repo.add_circle_person("X", target_gap_days=0)


def test_deleting_the_birthday_person_keeps_the_row(session: Session) -> None:
    repo = Repository(session)
    bid = repo.add_person("Mette", 5, 17, None, None, T0).id
    repo.add_circle_person("Mette", birthday_id=bid)
    repo.delete_person(bid)
    session.expire_all()
    [row] = repo.list_circle_people()
    assert row.birthday_id is None


def test_migration_upgrades_and_downgrades(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert "circle_person" in inspect(engine).get_table_names()
    try:
        command.downgrade(config, "0042")
        assert "circle_person" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "circle_person" in inspect(engine).get_table_names()
