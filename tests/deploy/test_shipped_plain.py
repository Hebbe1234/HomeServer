"""deploy/shipped_plain.py with a fake hub, claude and git."""

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("shipped_plain", ROOT / "deploy" / "shipped_plain.py")
assert spec and spec.loader
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)


def item(sentence: str, plain: str | None = None) -> dict[str, Any]:
    return {"area": sentence.split(":")[0], "sentence": sentence, "link": None, "plain": plain}


WEEKS = [
    {"week": "2026-W52", "items": [item("Moot detector: card"), item("Fuel: x", "Done")]},
    {"week": "2026-W51", "items": [item("Person card: page")]},
]


def test_only_items_without_plain_text_are_asked_for() -> None:
    assert [(w, i["sentence"]) for w, i in sp.missing(WEEKS)] == [
        ("2026-W52", "Moot detector: card"),
        ("2026-W51", "Person card: page"),
    ]


def test_prompt_numbers_each_item_and_carries_its_commit_text() -> None:
    prompt = sp.build_prompt(sp.missing(WEEKS), lambda area: f"body about {area}")
    assert "## 1\nMoot detector: card\nbody about Moot detector" in prompt
    assert "## 2\nPerson card: page\nbody about Person card" in prompt
    assert "Fuel" not in prompt


def test_answers_are_grouped_by_week_and_unknown_numbers_ignored() -> None:
    out = "=== 1 ===\nIt asks which\nto-dos to drop.\n=== END ===\n=== 9 ===\nx\n=== END ===\n"
    assert sp.parse_answers(out, sp.missing(WEEKS)) == {
        "2026-W52": [{"sentence": "Moot detector: card", "plain": "It asks which to-dos to drop."}]
    }


def test_run_posts_each_week_and_reports_success() -> None:
    posted: list[dict[str, Any]] = []
    answer = "=== 1 ===\nOne.\n=== END ===\n=== 2 ===\nTwo.\n=== END ===\n"
    rc = sp.run(lambda: WEEKS, posted.append, lambda p: (0, answer), lambda a: "")
    assert rc == 0
    assert [p["week"] for p in posted] == ["2026-W52", "2026-W51"]


def test_run_fails_when_claude_gives_nothing() -> None:
    posted: list[dict[str, Any]] = []
    assert sp.run(lambda: WEEKS, posted.append, lambda p: (0, ""), lambda a: "") == 1
    assert posted == []


def test_nothing_missing_means_no_claude_call() -> None:
    def boom(prompt: str) -> tuple[int, str]:
        raise AssertionError("claude called")

    assert sp.run(lambda: [], lambda p: None, boom, lambda a: "") == 0


def test_claude_env_works_from_cron(tmp_path: Path) -> None:
    token = tmp_path / ".config" / "claude" / "token.env"
    token.parent.mkdir(parents=True)
    token.write_text("# comment\nexport CLAUDE_CODE_OAUTH_TOKEN='abc'\n")
    env = sp.claude_env({"PATH": "/usr/bin"}, tmp_path)
    assert env["PATH"].split(":")[0] == str(tmp_path / ".local" / "bin")
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "abc"  # noqa: S105


def test_redo_asks_again_for_items_that_already_have_text() -> None:
    assert len(sp.missing(WEEKS, redo=True)) == 3
