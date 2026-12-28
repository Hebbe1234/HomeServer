from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from homeserver.core.config import Settings
from homeserver.sources.claude_usage.prompts import iter_user_prompts, normalise

FIXTURE = Path(__file__).parent.parent / "fixtures" / "retyped" / "-home-user-HomeServer"


def test_yields_only_own_typed_prompts() -> None:
    got = list(iter_user_prompts(FIXTURE / "sess-r.jsonl"))
    assert got == [
        (datetime(2026, 1, 5, 9, 0, tzinfo=UTC), "sess-r", "Make it work on the phone too!"),
        (
            datetime(2026, 1, 6, 9, 0, tzinfo=UTC),
            "sess-r",
            "Keep the Danish text out of the code, please",
        ),
        (
            datetime(2026, 1, 7, 9, 0, tzinfo=UTC),
            "sess-r",
            "Don't touch the shared clone\never again",
        ),
    ]


def test_missing_file_yields_nothing(tmp_path: Path) -> None:
    assert list(iter_user_prompts(tmp_path / "nope.jsonl")) == []


def test_normalise_lowercases_strips_punctuation_and_stop_words() -> None:
    assert normalise("Make it work on the phone too!") == ["make", "work", "phone"]
    assert normalise("Hold dansk tekst ude af koden, og det er vigtigt") == [
        "hold",
        "dansk",
        "tekst",
        "ude",
        "koden",
        "vigtigt",
    ]
    assert normalise("  ...  ") == []


def test_normalise_keeps_danish_letters() -> None:
    assert normalise("Ændr søgningen på åbning") == ["ændr", "søgningen", "åbning"]


def test_flag_defaults_off() -> None:
    s = Settings(  # type: ignore[call-arg]
        _env_file=None, database_url="postgresql://u@h/db", home_lat=55.68, home_lon=12.57
    )
    assert s.retyped_enabled is False


def test_skips_interrupt_markers_added_by_claude_code(tmp_path: Path) -> None:
    path = tmp_path / "sess-i.jsonl"
    lines = [
        {
            "type": "user",
            "timestamp": "2026-01-05T09:00:00Z",
            "message": {"role": "user", "content": [{"type": "text", "text": text}]},
        }
        for text in (
            "[Request interrupted by user]",
            "[Request interrupted by user for tool use]",
            "why was the request interrupted by user?",
        )
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")

    assert [text for _, _, text in iter_user_prompts(path)] == [
        "why was the request interrupted by user?"
    ]
