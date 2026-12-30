import os
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from homeserver.store.db import make_engine
from tests.integration.guard import check_test_database_url

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("HOMESERVER_TEST_DATABASE_URL")
    if not url:
        pytest.skip("HOMESERVER_TEST_DATABASE_URL is not set; skipping integration tests")
    try:
        check_test_database_url(url, os.environ.get("HOMESERVER_DATABASE_URL"))
    except ValueError as exc:
        # Never fall through to the schema wipe below.
        pytest.exit(f"UNSAFE TEST DATABASE, aborting: {exc}", returncode=2)
    return url


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    """Engine on a fresh schema built by Alembic `upgrade head` once per test session."""
    engine = make_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def seeded_tables(engine: Engine) -> frozenset[str]:
    """Tables the migrations fill; the cleanup below leaves them alone."""
    with engine.connect() as conn:
        return frozenset(_tables_with_rows(conn))


def _tables_with_rows(conn: Connection) -> list[str]:
    names = conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
    query = " UNION ALL ".join(  # table names come from the catalog, not from input
        f"SELECT '{name}' WHERE EXISTS (SELECT 1 FROM \"{name}\")"  # noqa: S608
        for name in names
    )
    return list(conn.scalars(text(query)))


@pytest.fixture(autouse=True)
def _remove_committed_rows(request: pytest.FixtureRequest) -> Iterator[None]:
    """Empty what a test committed past the rolled-back session, so later tests start clean.

    Autouse, so it is set up before `session` and torn down after its rollback.
    """
    if "database_url" not in request.fixturenames:
        yield
        return
    engine: Engine = request.getfixturevalue("engine")
    seeded: frozenset[str] = request.getfixturevalue("seeded_tables")
    yield
    with engine.begin() as conn:
        dirty = [f'"{name}"' for name in _tables_with_rows(conn) if name not in seeded]
        if dirty:
            conn.execute(text(f"TRUNCATE {', '.join(dirty)} RESTART IDENTITY CASCADE"))


class _LockedSession(Session):
    """Takes turns: tests hand this one session to app code that writes from worker threads.

    Production opens a session per use; here the auth log and the MCP ledger would otherwise
    flush or commit while a tool is reading ("Session is already flushing").
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._lock = threading.RLock()

    def _execute_internal(self, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return super()._execute_internal(*args, **kwargs)

    def flush(self, *args: Any, **kwargs: Any) -> None:
        with self._lock:
            super().flush(*args, **kwargs)

    def commit(self) -> None:
        with self._lock:
            super().commit()

    def rollback(self) -> None:
        with self._lock:
            super().rollback()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session whose work is rolled back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = _LockedSession(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
