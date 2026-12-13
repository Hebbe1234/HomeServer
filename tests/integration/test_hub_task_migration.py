from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

from tests.integration.conftest import REPO_ROOT


def test_migration_creates_and_drops_hub_task(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    insp = inspect(engine)
    assert "hub_task" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("hub_task")}
    assert {"key", "todoist_task_id", "state", "created_at", "closed_at"} <= cols
    try:
        command.downgrade(config, "0056")
        assert "hub_task" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "hub_task" in inspect(engine).get_table_names()
