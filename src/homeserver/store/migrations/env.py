from alembic import context

from homeserver.core.config import get_settings
from homeserver.store.db import make_engine
from homeserver.store.models import Base

config = context.config
target_metadata = Base.metadata
# Tables of removed features, kept in the database so their data is not lost.
RETIRED_TABLES = {"quest"}


def _database_url() -> str:
    return config.get_main_option("sqlalchemy.url") or get_settings().database_url


def _include_name(name: str | None, type_: str, parent_names: object) -> bool:
    return not (type_ == "table" and name in RETIRED_TABLES)


def run_migrations_online() -> None:
    engine = make_engine(_database_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, include_name=_include_name
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()
