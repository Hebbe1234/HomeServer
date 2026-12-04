import pytest

from homeserver import cli


def test_backfill_calendar_is_dispatched(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr(cli.backfill, "main", lambda argv: seen.append(list(argv)) or 0)
    assert cli.main(["backfill-calendar", "--years", "2"]) == 0
    assert seen == [["--years", "2"]]


def test_backfill_nature_is_dispatched(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr(cli.nature_backfill, "main", lambda argv: seen.append(list(argv)) or 0)
    assert cli.main(["backfill-nature", "--years", "3"]) == 0
    assert seen == [["--years", "3"]]
