from pathlib import Path

import pytest

from homeserver.hubctl import COMMAND_NAMES

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs" / "hubctl.md").read_text()


@pytest.mark.parametrize("name", COMMAND_NAMES)
def test_every_command_is_documented(name: str) -> None:
    assert f"`hub {name}" in DOC


def test_motd_installer_is_referenced() -> None:
    assert "deploy/install-hub-motd.sh" in DOC


def test_readme_links_doc() -> None:
    assert "docs/hubctl.md" in (ROOT / "README.md").read_text()
