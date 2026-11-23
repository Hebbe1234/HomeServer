from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository

OpenRepo = Callable[[], AbstractContextManager[Repository]]

CONNECT_TIMEOUT_SECONDS = 10


def make_engine(database_url: str) -> Engine:
    """Create an engine (no connection is made yet) using the psycopg 3 driver."""
    url = make_url(database_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    return create_engine(
        url, pool_pre_ping=True, connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS}
    )


def make_open_repo(engine: Engine) -> OpenRepo:
    """The one way to get a Repository on its own session: `with open_repo() as repo: ...`."""

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        with Session(engine) as session:
            yield Repository(session)

    return open_repo
