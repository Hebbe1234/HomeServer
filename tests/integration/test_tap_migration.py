from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

from tests.integration.conftest import REPO_ROOT


def test_migration_creates_and_drops_tap_tables(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert {"tap_tag", "tap_event"} <= set(inspect(engine).get_table_names())
    try:
        command.downgrade(config, "0057")
        assert not {"tap_tag", "tap_event"} & set(inspect(engine).get_table_names())
    finally:
        command.upgrade(config, "head")
    assert "tap_event" in inspect(engine).get_table_names()


def test_timer_columns_exist(engine: Engine) -> None:
    insp = inspect(engine)
    assert "timer_minutes" in {c["name"] for c in insp.get_columns("tap_tag")}
    assert "due_at" in {c["name"] for c in insp.get_columns("tap_event")}
