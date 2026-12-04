from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

from tests.integration.conftest import REPO_ROOT


def test_migration_creates_and_drops_mcp_call(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    cols = {c["name"] for c in inspect(engine).get_columns("mcp_call")}
    assert {"token_name", "tool", "sensitivity", "sources", "rows", "bytes", "args_hash"} <= cols
    try:
        command.downgrade(config, "0028")
        assert "mcp_call" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "mcp_call" in inspect(engine).get_table_names()
