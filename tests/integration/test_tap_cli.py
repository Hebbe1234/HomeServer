from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.store.repo import Repository
from homeserver.tap import TapRepo
from homeserver.tap_cli import create, listing, main


def opener(session: Session):  # type: ignore[no-untyped-def]
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    return open_repo


def test_create_prints_url_once_and_token_works(session: Session) -> None:
    url = create(opener(session), "https://hub.example/", "Meds", "log", None)
    assert url.startswith("https://hub.example/tap/")
    path, _, token = url.partition("?t=")
    tag_id = int(path.rsplit("/", 1)[1])
    assert TapRepo(session).authorize(tag_id, token) is not None
    assert token not in "\n".join(listing(opener(session)))


def test_main_needs_a_base_url(session: Session, capsys: object) -> None:
    settings = Settings(database_url="postgresql://x/y", home_lat=55.68, home_lon=12.57)
    assert main(["create", "x"], open_repo=opener(session), settings=settings) == 1
    assert (
        main(
            ["create", "x", "--action", "ack"],
            open_repo=opener(session),
            settings=settings,
        )
        == 1
    )


def test_create_timer_with_minutes(session: Session) -> None:
    url = create(opener(session), "https://hub.example", "Laundry", "timer", None, minutes=55)
    tag_id = int(url.partition("?t=")[0].rsplit("/", 1)[1])
    assert TapRepo(session).list_tags()[0].timer_minutes == 55
    assert tag_id
