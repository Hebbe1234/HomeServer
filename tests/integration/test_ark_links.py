from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver.api.events import build_dossier_body
from homeserver.api.films import build_films
from homeserver.api.nature import build_nature
from homeserver.core.config import Settings
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_events_api import T0, _store
from tests.integration.test_films_api import NOW as FILMS_NOW
from tests.integration.test_films_api import seed as seed_films
from tests.integration.test_nature_api import NOW as NATURE_NOW
from tests.integration.test_nature_api import _seed as seed_nature

ARK = "http://kiwix:8080"


def _settings(database_url: str, ark_url: str | None) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57, ark_url=ark_url)


def _fake(monkeypatch: pytest.MonkeyPatch, module: str) -> list[tuple[str | None, str, str]]:
    calls: list[tuple[str | None, str, str]] = []

    def fake(base: str | None, title: str, lang: str = "da") -> str | None:
        calls.append((base, title, lang))
        return f"{base}/content/x/{title.replace(' ', '_')}" if base else None

    monkeypatch.setattr(f"homeserver.api.{module}.ark_link", fake)
    return calls


def _dossier(session: Session) -> None:
    _store(
        session,
        T0,
        [
            {
                "id": "d1",
                "summary": "Aalborg Zoo",
                "start": "2026-11-25T18:00:00+01:00",
                "end": "2026-11-25T19:00:00+01:00",
                "all_day": False,
            }
        ],
    )


def _dossier_body(session: Session, settings: Settings) -> dict[str, object]:
    _dossier(session)
    body = build_dossier_body(
        Repository(session), settings, FixedClock(T0 + timedelta(minutes=5)), "d1"
    )
    assert body is not None
    return body.model_dump(mode="json", exclude_none=True)


def test_dossier_has_ark_url_when_on(
    database_url: str, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _fake(monkeypatch, "events")
    body = _dossier_body(session, _settings(database_url, ARK))
    assert body["ark_url"] == f"{ARK}/content/x/Aalborg_Zoo"
    assert calls == [(ARK, "Aalborg Zoo", "da")]


def test_dossier_unchanged_when_off(database_url: str, session: Session) -> None:
    body = _dossier_body(session, _settings(database_url, None))
    assert "ark_url" not in body


def test_nature_species_have_ark_url_when_on(
    database_url: str, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _fake(monkeypatch, "nature")
    seed_nature(session)
    out = build_nature(Repository(session), _settings(database_url, ARK), FixedClock(NATURE_NOW))
    assert out.top_species
    assert all(
        t.ark_url == f"{ARK}/content/x/{t.species.replace(' ', '_')}" for t in out.top_species
    )
    assert {c[1] for c in calls} == {t.species for t in out.top_species}


def test_nature_species_null_when_off(database_url: str, session: Session) -> None:
    seed_nature(session)
    out = build_nature(Repository(session), _settings(database_url, None), FixedClock(NATURE_NOW))
    assert out.top_species and all(t.ark_url is None for t in out.top_species)


def test_films_have_ark_url_when_on(
    database_url: str, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _fake(monkeypatch, "films")
    seed_films(session)
    body = build_films(Repository(session), _settings(database_url, ARK), FixedClock(FILMS_NOW), 90)
    assert body is not None and body.films
    assert body.films[0].ark_url == f"{ARK}/content/x/Alpha"
    assert calls[0] == (ARK, "Alpha", "en")


def test_films_null_when_off(database_url: str, session: Session) -> None:
    seed_films(session)
    body = build_films(
        Repository(session), _settings(database_url, None), FixedClock(FILMS_NOW), 90
    )
    assert body is not None and all(f.ark_url is None for f in body.films)
