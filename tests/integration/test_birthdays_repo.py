from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.integration.conftest import REPO_ROOT

T0 = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo(session: Session) -> Repository:
    return Repository(session)


def test_add_and_list_people(repo: Repository) -> None:
    ada = repo.add_person("Ada", 12, 10, 1815, "likes maths", T0)
    bob = repo.add_person("Bob", 2, 29, None, None, T0)

    assert ada.id != bob.id
    assert ada.birth_year == 1815 and ada.notes == "likes maths"
    assert bob.birth_year is None and bob.notes is None
    assert [p.name for p in repo.list_people()] == ["Ada", "Bob"]


def test_feb_29_without_year_is_allowed(repo: Repository) -> None:
    assert repo.add_person("Leap", 2, 29, None, None, T0).birth_day == 29


@pytest.mark.parametrize(
    ("month", "day", "year"),
    [(0, 1, None), (13, 1, None), (1, 0, None), (4, 31, None), (2, 30, None), (2, 29, 2001)],
)
def test_invalid_dates_are_rejected(
    repo: Repository, month: int, day: int, year: int | None
) -> None:
    with pytest.raises(ValueError):
        repo.add_person("X", month, day, year, None, T0)
    assert repo.list_people() == []


def test_empty_name_is_rejected(repo: Repository) -> None:
    with pytest.raises(ValueError):
        repo.add_person("  ", 1, 1, None, None, T0)


def test_update_person(repo: Repository) -> None:
    p = repo.add_person("Ada", 12, 10, None, None, T0)

    updated = repo.update_person(p.id, name="Ada L", birth_month=12, birth_day=11, notes="n")

    assert updated is not None
    assert (updated.name, updated.birth_day, updated.notes) == ("Ada L", 11, "n")
    assert repo.update_person(p.id + 999, name="Nobody") is None
    with pytest.raises(ValueError):
        repo.update_person(p.id, birth_month=2, birth_day=30)


def test_update_can_clear_optional_fields(repo: Repository) -> None:
    p = repo.add_person("Ada", 12, 10, 1815, "x", T0)
    updated = repo.update_person(p.id, birth_year=None, notes=None)
    assert updated is not None
    assert updated.birth_year is None and updated.notes is None


def test_delete_person_cascades_to_gift_ideas(repo: Repository) -> None:
    p = repo.add_person("Ada", 12, 10, None, None, T0)
    repo.add_gift_idea(p.id, "book", T0)

    assert repo.delete_person(p.id) is True
    assert repo.list_people() == []
    assert repo.list_gift_ideas(p.id) == []
    assert repo.delete_person(p.id) is False


def test_gift_ideas(repo: Repository) -> None:
    p = repo.add_person("Ada", 12, 10, None, None, T0)
    other = repo.add_person("Bob", 1, 1, None, None, T0)
    a = repo.add_gift_idea(p.id, "book", T0)
    repo.add_gift_idea(p.id, "scarf", T0)
    repo.add_gift_idea(other.id, "mug", T0)

    assert a.done is False
    assert [g.text for g in repo.list_gift_ideas(p.id)] == ["book", "scarf"]
    assert repo.mark_gift_idea_done(a.id) is True
    assert [g.done for g in repo.list_gift_ideas(p.id)] == [True, False]
    assert repo.mark_gift_idea_done(a.id + 999) is False


def test_gift_idea_for_unknown_person_or_empty_text(repo: Repository) -> None:
    p = repo.add_person("Ada", 12, 10, None, None, T0)
    with pytest.raises(ValueError):
        repo.add_gift_idea(p.id + 999, "book", T0)
    with pytest.raises(ValueError):
        repo.add_gift_idea(p.id, " ", T0)


@pytest.fixture
def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_migration_downgrade_and_upgrade(engine: Engine, alembic_config: Config) -> None:
    assert {"person", "gift_idea"} <= set(inspect(engine).get_table_names())
    try:
        command.downgrade(alembic_config, "0002")
        names = set(inspect(engine).get_table_names())
        assert "person" not in names and "gift_idea" not in names
    finally:
        command.upgrade(alembic_config, "head")
    assert {"person", "gift_idea"} <= set(inspect(engine).get_table_names())


def test_delete_gift_idea(repo: Repository) -> None:
    person = repo.add_person("Mette", 12, 1, None, None, datetime(2026, 11, 24, tzinfo=UTC))
    gift = repo.add_gift_idea(person.id, "scarf", datetime(2026, 11, 24, tzinfo=UTC))
    assert repo.delete_gift_idea(gift.id) is True
    assert repo.delete_gift_idea(gift.id) is False
    assert repo.list_gift_ideas(person.id) == []
