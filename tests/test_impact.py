import json
from pathlib import Path

import pytest

from homeserver import hubctl
from homeserver.impact import impacted, load_map

MAP = {
    "files": {
        "src/homeserver/leaf.py": ["tests/test_a.py", "tests/unit/test_b.py"],
        "src/homeserver/other.py": ["tests/test_c.py"],
    }
}


def test_hit_lists_exactly_the_mapped_tests() -> None:
    r = impacted(["src/homeserver/leaf.py"], MAP)
    assert r.tests == ["tests/test_a.py", "tests/unit/test_b.py"]
    assert not r.unknown
    assert r.python_paths == ["src/homeserver/leaf.py"]


def test_union_over_several_files_is_sorted_and_deduplicated() -> None:
    r = impacted(["src/homeserver/other.py", "src/homeserver/leaf.py", "tests/test_a.py"], MAP)
    assert r.tests == ["tests/test_a.py", "tests/test_c.py", "tests/unit/test_b.py"]
    assert not r.unknown


def test_changed_test_file_selects_itself() -> None:
    r = impacted(["tests/test_new.py"], MAP)
    assert r.tests == ["tests/test_new.py"]
    assert not r.unknown


def test_file_missing_from_map_is_unknown() -> None:
    r = impacted(["src/homeserver/brand_new.py"], MAP)
    assert r.unknown
    assert any("brand_new.py" in x for x in r.reasons)


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml",
        "uv.lock",
        "Dockerfile",
        "docker-compose.yml",
        "tests/conftest.py",
        "tests/helpers.py",
        "src/homeserver/store/migrations/versions/0099_x.py",
        "src/homeserver/grafana/views.sql",
    ],
)
def test_always_full_files_are_unknown(path: str) -> None:
    assert impacted([path], MAP).unknown


def test_web_only_gives_web_checks_and_no_python_tests() -> None:
    r = impacted(["web/src/App.tsx"], MAP)
    assert not r.unknown
    assert r.tests == []
    assert r.web_checks == ["npx tsc --noEmit", "npx eslint web/src/App.tsx"]


def test_no_map_is_unknown_with_hint() -> None:
    r = impacted(["src/homeserver/leaf.py"], None)
    assert r.unknown
    assert any("build" in x for x in r.reasons)


def test_docs_only_is_nothing_to_run() -> None:
    r = impacted(["docs/x.md", "README.md"], MAP)
    assert not r.unknown
    assert r.tests == [] and r.web_checks == []


def test_load_map_missing_and_broken(tmp_path: Path) -> None:
    assert load_map(tmp_path / "none.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("not json")
    assert load_map(bad) is None
    good = tmp_path / "good.json"
    good.write_text(json.dumps(MAP))
    assert load_map(good) == MAP


def _run(args: list[str], diff: list[str], mapfile: Path) -> tuple[int, str]:
    import contextlib
    import io

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = hubctl.main(["impacted", "--map", str(mapfile), *args], git_diff=lambda base: diff)
    return code, buf.getvalue()


def test_cli_prints_tests_and_paths(tmp_path: Path) -> None:
    m = tmp_path / "m.json"
    m.write_text(json.dumps(MAP))
    code, out = _run([], ["src/homeserver/leaf.py"], m)
    assert code == 0
    lines = out.splitlines()
    assert "tests/test_a.py" in lines and "tests/unit/test_b.py" in lines
    assert "ruff: src/homeserver/leaf.py" in lines
    assert "mypy: src/homeserver/leaf.py" in lines


def test_cli_unknown_exits_3(tmp_path: Path) -> None:
    code, out = _run([], ["pyproject.toml"], tmp_path / "missing.json")
    assert code == 3
    assert "unknown: run the full suite" in out


def test_hub_impacted_outside_a_git_repo_says_so_instead_of_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    assert hubctl.main(["impacted"]) == hubctl.EXIT_CONFIG

    err = capsys.readouterr().err
    assert "git repository" in err
    assert len(err.splitlines()) <= 3


def test_git_changed_files_includes_uncommitted_and_untracked(tmp_path: Path) -> None:
    import subprocess

    from homeserver.hubctl import git_changed_files

    def git(*a: str) -> None:
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: S603, S607

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (tmp_path / "a.py").write_text("1\n")
    (tmp_path / "b.py").write_text("1\n")
    git("add", ".")
    git("commit", "-q", "-m", "init")
    (tmp_path / "a.py").write_text("2\n")  # unstaged
    (tmp_path / "b.py").write_text("2\n")
    git("add", "b.py")  # staged
    (tmp_path / "c.py").write_text("new\n")  # untracked
    import os

    old = os.getcwd()
    os.chdir(tmp_path)
    try:
        assert sorted(git_changed_files("HEAD")) == ["a.py", "b.py", "c.py"]
    finally:
        os.chdir(old)
