import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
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


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session whose work is rolled back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
