from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import Session

from homeserver.store.repo import GOAL_METRICS, Repository
from tests.integration.conftest import REPO_ROOT

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
START, END = date(2027, 1, 1), date(2027, 12, 31)


@pytest.fixture
def repo(session: Session) -> Repository:
    return Repository(session)


def test_metrics_constant() -> None:
    assert {"manual", "films_watched", "library_loans"} <= set(GOAL_METRICS)


def test_add_list_and_archive_goal(repo: Repository) -> None:
    a = repo.add_goal("Read", "manual", 12, "books", START, END, T0)
    b = repo.add_goal("Films", "films_watched", 50, None, START, END, T0)

    assert a.archived is False and a.unit == "books" and b.unit is None
    assert [g.name for g in repo.list_goals()] == ["Read", "Films"]
    assert repo.archive_goal(a.id) is True
    assert [g.name for g in repo.list_goals()] == ["Films"]
    assert [g.name for g in repo.list_goals(include_archived=True)] == ["Read", "Films"]
    assert repo.archive_goal(a.id + 999) is False


@pytest.mark.parametrize(
    ("name", "metric", "target", "start", "end"),
    [
        (" ", "manual", 1, START, END),
        ("x", "bogus", 1, START, END),
        ("x", "manual", 0, START, END),
        ("x", "manual", -1, START, END),
        ("x", "manual", 1, END, START),
        ("x", "manual", 1, START, START),
    ],
)
def test_invalid_goals_are_rejected(
    repo: Repository, name: str, metric: str, target: float, start: date, end: date
) -> None:
    with pytest.raises(ValueError):
        repo.add_goal(name, metric, target, None, start, end, T0)
    assert repo.list_goals() == []


def test_entries_round_trip_and_only_on_manual_goals(repo: Repository) -> None:
    g = repo.add_goal("Read", "manual", 12, None, START, END, T0)
    other = repo.add_goal("Films", "films_watched", 5, None, START, END, T0)

    e = repo.add_goal_entry(g.id, 1.5, date(2027, 2, 1), "good")
    repo.add_goal_entry(g.id, 2, date(2027, 2, 2), None)

    assert (e.amount, e.note, e.entry_date) == (1.5, "good", date(2027, 2, 1))
    assert [x.amount for x in repo.list_goal_entries(g.id)] == [1.5, 2]
    with pytest.raises(ValueError):
        repo.add_goal_entry(other.id, 1, START, None)
    with pytest.raises(ValueError):
        repo.add_goal_entry(g.id + 999, 1, START, None)


@pytest.fixture
def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_migration_downgrade_and_upgrade(engine: Engine, alembic_config: Config) -> None:
    assert {"goal", "goal_entry"} <= set(inspect(engine).get_table_names())
    try:
        command.downgrade(alembic_config, "0003")
        names = set(inspect(engine).get_table_names())
        assert "goal" not in names and "goal_entry" not in names
        assert "person" in names
    finally:
        command.upgrade(alembic_config, "head")
    assert {"goal", "goal_entry"} <= set(inspect(engine).get_table_names())


def test_migration_downgrade_with_populated_tables(engine: Engine, alembic_config: Config) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO goal (id, name, metric, target, period_start, period_end, created_at)"
                " VALUES (9001, 'Read', 'manual', 12, '2027-01-01', '2027-12-31', now())"
            )
        )
        conn.execute(
            text(
                "INSERT INTO goal_entry (goal_id, amount, entry_date)"
                " VALUES (9001, 1, '2027-01-02')"
            )
        )
    try:
        command.downgrade(alembic_config, "0003")
        assert "goal" not in set(inspect(engine).get_table_names())
    finally:
        command.upgrade(alembic_config, "head")
    assert {"goal", "goal_entry"} <= set(inspect(engine).get_table_names())


def test_network_label_migration_downgrade_and_upgrade(
    engine: Engine, alembic_config: Config
) -> None:
    assert "network_device_label" in set(inspect(engine).get_table_names())
    try:
        command.downgrade(alembic_config, "0004")
        assert "network_device_label" not in set(inspect(engine).get_table_names())
    finally:
        command.upgrade(alembic_config, "head")
    assert "network_device_label" in set(inspect(engine).get_table_names())
