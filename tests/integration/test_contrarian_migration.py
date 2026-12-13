from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

from tests.integration.conftest import REPO_ROOT


def test_migration_creates_and_drops_contrarian_pick(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("contrarian_pick")}
    assert {"month", "tmdb_id", "title", "reason", "available_on", "verdict", "verdict_at"} <= cols
    try:
        command.downgrade(config, "0060")
        assert "contrarian_pick" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "contrarian_pick" in inspect(engine).get_table_names()
