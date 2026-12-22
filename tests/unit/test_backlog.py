import pytest

from homeserver.backlog import fate_of, gist_of, kind_of, parent_of


@pytest.mark.parametrize(
    ("labels", "title", "kind"),
    [
        (["idea"], "Rain radar", "idea"),
        (["idea", "epic"], "Big", "epic"),
        (["epic"], "Big", "epic"),
        ([], "Epic: remote access", "epic"),
        (["bug"], "Fix it", "task"),
        ([], "Plain", "task"),
    ],
)
def test_kind_of(labels: list[str], title: str, kind: str) -> None:
    assert kind_of(labels, title) == kind


@pytest.mark.parametrize(
    ("state", "reason", "fate"),
    [
        ("open", None, "open"),
        ("open", "reopened", "open"),
        ("closed", "completed", "built"),
        ("closed", None, "built"),
        ("closed", "not_planned", "rejected"),
    ],
)
def test_fate_of(state: str, reason: str | None, fate: str) -> None:
    assert fate_of(state, reason) == fate


def test_gist_skips_headings_and_part_of() -> None:
    body = "## Why\n\nPart of #1522\n\nA map   of the\tbacklog.\nSecond line."
    assert gist_of(body) == "A map   of the\tbacklog.".replace("   ", " ").replace("\t", " ")


def test_gist_is_capped_and_empty_safe() -> None:
    assert gist_of(None) == "" and gist_of("# only heading") == ""
    out = gist_of("x" * 500)
    assert len(out) == 200 and out.endswith("…")


def test_parent_of() -> None:
    assert parent_of("Part of #1522\n\n**Do**") == 1522
    assert parent_of("nothing") is None and parent_of(None) is None
