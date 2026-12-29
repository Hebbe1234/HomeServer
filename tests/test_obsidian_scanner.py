import shutil
from pathlib import Path

import pytest

from homeserver.sources.obsidian.scanner import scan_vault

FIXTURE = Path(__file__).parent / "fixtures" / "obsidian_vault"


def paths(root: Path = FIXTURE, **kw) -> list[str]:  # type: ignore[no-untyped-def]
    return [n.path for n in scan_vault(root, **kw)]


def test_scan_sorted_and_skips_private_and_system_folders() -> None:
    result = paths()
    assert result == sorted(result)
    assert "Dagbog/2026-12-01.md" in result
    assert "Projekter/Ødelagt-yaml.md" in result
    for hidden in ("Projekter/Frontmatter-privat.md", "Projekter/Tag-privat.md"):
        assert hidden not in result
    assert not [p for p in result if p.startswith((".obsidian", ".trash"))]


def test_folder_allow_list_and_exclude() -> None:
    assert {p.split("/")[0] for p in paths(folders=["Dagbog", "Projekter"])} == {
        "Dagbog",
        "Projekter",
    }
    result = paths(folders=["Dagbog", "Projekter"], exclude=["Ødelagt-yaml.md", "Dagbog"])
    assert "Projekter/Ødelagt-yaml.md" not in result
    assert not [p for p in result if p.startswith("Dagbog")]
    assert "Privat/Hemmelig.md" not in paths(folders=["Dagbog"])
    assert "Privat/Hemmelig.md" in paths()
    assert "Privat/Hemmelig.md" not in paths(exclude=["Privat"])


def test_parsed_content_from_fixture() -> None:
    notes = {n.path: n for n in scan_vault(FIXTURE, folders=["Dagbog", "Projekter"])}
    day = notes["Dagbog/2026-12-01.md"]
    assert day.title == "Søndagstur på Ærø"
    assert day.links == ("Projekter/Hjemmeserver", "Indkøb")
    assert set(day.tags) == {"dagbog", "sundhed", "udendørs", "dagbog/tur"}
    assert notes["Projekter/Hjemmeserver.md"].title == "Hjemmeserver"
    assert notes["Projekter/Indkøb.md"].title == "Indkøb"


@pytest.mark.parametrize("bad", ["../x", "a/../../x", "/etc"])
def test_folder_escaping_the_root_is_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        scan_vault(FIXTURE, folders=[bad])
    with pytest.raises(ValueError):
        scan_vault(FIXTURE, exclude=[bad])


def test_missing_root_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        scan_vault(tmp_path / "nej")


def test_symlinks_outside_the_root_are_not_followed(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    shutil.copytree(FIXTURE, vault)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "stjaalet.md").write_text("# Stjålet")
    (vault / "Projekter" / "fil.md").symlink_to(outside / "stjaalet.md")
    (vault / "Projekter" / "mappe").symlink_to(outside, target_is_directory=True)
    (vault / "Dagbog" / "abs.md").symlink_to("/etc/hostname")
    (vault / "Linked").symlink_to(outside, target_is_directory=True)
    result = paths(vault)
    assert not [p for p in result if "stjaalet" in p or "fil.md" in p or "mappe" in p]
    assert "Dagbog/abs.md" not in result
    assert not [p for p in result if p.startswith("Linked")]
    assert paths(vault, folders=["Linked"]) == []


def test_symlink_inside_the_root_is_fine(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    shutil.copytree(FIXTURE, vault)
    (vault / "Alias.md").symlink_to(vault / "Projekter" / "Indkøb.md")
    assert "Alias.md" in paths(vault)
