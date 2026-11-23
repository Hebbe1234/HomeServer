"""The observability runbook only names env vars that exist, and the README links to it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = ROOT / "docs" / "observability.md"
ENV_VAR = re.compile(r"\b((?:GRAFANA|LOKI|PROMTAIL|AGENT|COMPOSE)_[A-Z_]+)\b")


def _env_example_names() -> set[str]:
    text = (ROOT / ".env.example").read_text()
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, flags=re.MULTILINE))


def test_runbook_exists() -> None:
    assert RUNBOOK.is_file()


def test_every_env_var_in_the_runbook_is_in_env_example() -> None:
    named = set(ENV_VAR.findall(RUNBOOK.read_text()))
    assert named, "the runbook should name at least one variable"
    missing = named - _env_example_names()
    assert not missing, f"not in .env.example: {sorted(missing)}"


def test_runbook_covers_the_required_topics() -> None:
    text = RUNBOOK.read_text()
    for needle in (
        ":3000",
        "COMPOSE_FILE",
        "set-secret.sh",
        "AGENT_LOG_DIR",
        "14 days",
        "-mtime +14",
        "no backup",
        "#144",
        "#145",
    ):
        assert needle in text, needle


def test_readme_links_to_an_existing_runbook() -> None:
    readme = (ROOT / "README.md").read_text()
    links = re.findall(r"\]\((docs/observability\.md)\)", readme)
    assert links
    assert all((ROOT / link).is_file() for link in links)
