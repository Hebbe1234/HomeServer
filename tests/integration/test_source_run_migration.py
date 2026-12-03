from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect

from tests.integration.conftest import REPO_ROOT


def _config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_single_migration_head(database_url: str) -> None:
    assert len(ScriptDirectory.from_config(_config(database_url)).get_heads()) == 1


def test_migration_creates_and_drops_source_run(engine: Engine, database_url: str) -> None:
    config = _config(database_url)
    names = {i["name"] for i in inspect(engine).get_indexes("source_run")}
    assert "ix_source_run_source_started_at" in names
    try:
        command.downgrade(config, "0016")
        assert "source_run" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "source_run" in inspect(engine).get_table_names()


def test_migration_creates_and_drops_ui_card_retired(engine: Engine, database_url: str) -> None:
    config = _config(database_url)
    assert "ui_card_retired" in inspect(engine).get_table_names()
    try:
        command.downgrade(config, "0018")
        assert "ui_card_retired" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")


def test_migration_creates_and_drops_capture(engine: Engine, database_url: str) -> None:
    config = _config(database_url)
    assert "capture" in inspect(engine).get_table_names()
    names = {i["name"] for i in inspect(engine).get_indexes("capture")}
    assert "ix_capture_url_created_at" in names
    try:
        command.downgrade(config, "0020")
        assert "capture" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "capture" in inspect(engine).get_table_names()
