from fastapi import FastAPI

from homeserver.mcp.server import TODAY_MAX_LINES, render_today_resource
from tests.integration.test_mcp import (  # noqa: F401  (fixtures)
    app,
    clock,
    connect,
    settings,
    source,
)


async def test_lists_and_reads_hub_today(app: FastAPI) -> None:  # noqa: F811
    async with connect(app) as client:
        listed = await client.list_resources()
        read = await client.read_resource("hub://today")
        tools = await client.list_tools()

    assert [str(r.uri) for r in listed.resources] == ["hub://today"]
    assert listed.resources[0].mime_type == "text/markdown"
    assert len(read.contents) == 1
    text = getattr(read.contents[0], "text", "")
    assert text.startswith("# Today")
    assert "get_daily_brief" in {t.name for t in tools.tools}


def test_render_today_resource_caps_lines() -> None:
    brief_text = "\n".join(f"line {i}" for i in range(60))
    out = render_today_resource("2026-11-22", brief_text)
    assert len(out.splitlines()) <= TODAY_MAX_LINES
    assert out.splitlines()[0] == "# Today, 2026-11-22"


def test_render_today_resource_short_text_untouched() -> None:
    out = render_today_resource("2026-11-22", "a\nb")
    assert out == "# Today, 2026-11-22\n\na\nb"
