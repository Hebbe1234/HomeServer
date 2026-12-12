from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

from tests.integration.conftest import REPO_ROOT


def test_migration_creates_and_drops_meal_tables(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    names = set(inspect(engine).get_table_names())
    assert {"recipe", "meal_plan"} <= names
    try:
        command.downgrade(config, "0055")
        names = set(inspect(engine).get_table_names())
        assert not {"recipe", "meal_plan"} & names
    finally:
        command.upgrade(config, "head")
    assert "meal_plan" in inspect(engine).get_table_names()
