import pytest
from pydantic import ValidationError

from homeserver.core.config import Settings
from homeserver.sources.todoist.client import TodoistTask
from homeserver.sources.todoist.duration import effective_duration


def _settings(monkeypatch: pytest.MonkeyPatch, spec: str | None) -> Settings:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55.68")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12.57")
    if spec is None:
        monkeypatch.delenv("HOMESERVER_PENCIL_LABEL_DURATIONS", raising=False)
    else:
        monkeypatch.setenv("HOMESERVER_PENCIL_LABEL_DURATIONS", spec)
    return Settings(_env_file=None)  # type: ignore[call-arg]


def _task(labels: list[str], minutes: int | None = None) -> TodoistTask:
    return TodoistTask(
        id="1",
        content="x",
        due=None,
        priority=1,
        project_id="p",
        labels=labels,
        duration_minutes=minutes,
    )


def test_explicit_duration_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, "quick=15,admin=30")
    assert effective_duration(_task(["quick"], 50), s) == 50


def test_first_matching_label_default(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, "quick=15, admin=30")
    assert effective_duration(_task(["other", "admin", "quick"]), s) == 30


def test_none_without_match_or_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    assert effective_duration(_task(["x"]), _settings(monkeypatch, "quick=15")) is None
    assert effective_duration(_task(["quick"]), _settings(monkeypatch, None)) is None
    assert effective_duration(_task(["quick"]), _settings(monkeypatch, "")) is None


def test_works_on_stored_payload_dicts(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, "quick=15")
    assert effective_duration({"labels": ["quick"]}, s) == 15
    assert effective_duration({"labels": ["quick"], "duration_minutes": 5}, s) == 5
    assert effective_duration({}, s) is None


@pytest.mark.parametrize("spec", ["quick", "quick=0", "quick=abc", "=15", "a=1,,b", "a=-5"])
def test_malformed_setting_rejected(monkeypatch: pytest.MonkeyPatch, spec: str) -> None:
    with pytest.raises(ValidationError):
        _settings(monkeypatch, spec)
