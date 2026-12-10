from contextlib import contextmanager
from typing import Any

from homeserver.core.config import Settings
from homeserver.mcp.exposure import TOOL_TAGS, args_hash, count_rows, tag_for
from homeserver.mcp.server import McpDeps, build_mcp
from tests.helpers import FixedClock

LEVELS = {"public", "personal", "financial", "health"}


async def test_every_registered_tool_has_a_sensitivity_tag() -> None:
    @contextmanager
    def open_repo() -> Any:
        raise AssertionError("not used")
        yield

    settings = Settings(database_url="postgresql://u@h/db", home_lat=1, home_lon=1)
    mcp = build_mcp(McpDeps(settings, FixedClock(), lambda: [], open_repo))
    names = {t.name for t in await mcp.list_tools()}
    assert names - TOOL_TAGS.keys() == set(), "tool without a sensitivity tag"
    assert TOOL_TAGS.keys() - names == set(), "tag for a tool that does not exist"
    assert {tag.sensitivity for tag in TOOL_TAGS.values()} <= LEVELS


def test_untagged_tool_is_marked() -> None:
    assert tag_for("nope").sensitivity == "untagged"


def test_args_hash_is_stable_and_hides_values() -> None:
    a = args_hash({"q": "secret words", "limit": 3})
    assert a == args_hash({"limit": 3, "q": "secret words"})
    assert a != args_hash({"q": "other", "limit": 3})
    assert "secret" not in a
    assert len(a) == 64


def test_count_rows() -> None:
    assert count_rows(None) == 0
    assert count_rows({"result": [1, 2, 3]}) == 3
    assert count_rows({"a": [1], "b": [2, 3], "c": "x"}) == 3
    assert count_rows({"a": 1}) == 1


def test_get_pocket_is_tagged_personal() -> None:
    tag = tag_for("get_pocket")
    assert tag.sensitivity == "personal"
    assert {"library", "weather", "todoist", "gcal"} <= set(tag.sources)
