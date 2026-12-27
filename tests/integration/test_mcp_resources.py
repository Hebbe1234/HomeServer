from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.guest_mode import ManualGuest, save_manual
from homeserver.mcp.server import (
    TODAY_MAX_LINES,
    render_rules_resource,
    render_today_resource,
    render_week_resource,
)
from homeserver.store.repo import Repository
from tests.integration.test_mcp import (  # noqa: F401  (fixtures)
    T0,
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

    assert [str(r.uri) for r in listed.resources] == ["hub://today", "hub://week", "hub://rules"]
    assert {r.mime_type for r in listed.resources} == {"text/markdown"}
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


async def test_reads_hub_week_and_rules(app: FastAPI) -> None:  # noqa: F811
    async with connect(app) as client:
        week = await client.read_resource("hub://week")
        rules = await client.read_resource("hub://rules")

    assert getattr(week.contents[0], "text", "").startswith("# This week")
    assert getattr(rules.contents[0], "text", "").startswith("# Standing rules")


WEEK_MARGIN = {
    "total_minutes": 1200,
    "baseline_minutes": 1500,
    "squeezed": True,
    "overloaded_day": "2026-11-25",
    "blockers": [{"title": "Offsite", "minutes": 480, "day": "2026-11-25"}],
    "candidates": [{"kind": "task", "title": "Fix bike", "reason": "postponed 4x", "day": None}],
    "plans_line": "Plans ~1 100 kr",
}
WEEK_REVIEW = {
    "week_start": "2026-11-16",
    "week_end": "2026-11-22",
    "graveyard": {"tasks": [{"id": "1", "content": "Call bank", "postponements": 5}]},
    "overdue_rhythms": [{"title": "Dentist", "overdue_ratio": 1.5}],
    "inbox_total": 3,
    "triage_line": "3 items waiting",
    "margin_line": None,
}


def test_render_week_resource_sections() -> None:
    out = render_week_resource(WEEK_MARGIN, WEEK_REVIEW)
    assert out.startswith("# This week")
    assert "## Margin" in out and "20 h free" in out and "squeezed" in out
    assert "Offsite" in out and "Fix bike" in out and "Plans ~1 100 kr" in out
    assert "## Open loops" in out and "Call bank" in out and "Dentist" in out
    assert "3 items waiting" in out


def test_render_week_resource_omits_empty_sections() -> None:
    out = render_week_resource(None, {"graveyard": None, "overdue_rhythms": [], "inbox_total": 0})
    assert out == "# This week"


RULES = [
    {"label": "Home coordinates", "where": "env", "last_confirmed_at": "2026-11-01T10:00:00+01:00"},
    {"label": "Bin schedule", "where": "db", "last_confirmed_at": None},
]


def test_render_rules_resource_lists_confirmed_only() -> None:
    out = render_rules_resource(RULES)
    assert out.startswith("# Standing rules")
    assert "Home coordinates" in out and "2026-11-01" in out
    assert "Bin schedule" not in out


def test_render_rules_resource_empty() -> None:
    assert render_rules_resource([RULES[1]]) == "# Standing rules"


def _calls(session: Session) -> list[tuple[str, str, bool]]:
    session.flush()
    rows = session.execute(text("SELECT tool, sensitivity, ok FROM mcp_call ORDER BY id")).all()
    return [(r.tool, r.sensitivity, r.ok) for r in rows]


async def test_resource_reads_are_recorded_in_the_exposure_ledger(
    app: FastAPI,  # noqa: F811
    session: Session,
) -> None:
    session.execute(text("DELETE FROM mcp_call"))
    session.commit()
    async with connect(app) as client:
        await client.read_resource("hub://today")
        await client.read_resource("hub://rules")
    calls = _calls(session)
    assert [c[0] for c in calls] == ["hub://today", "hub://rules"]
    assert {c[1] for c in calls} == {"personal"}
    assert all(c[2] for c in calls)


async def test_resource_reads_in_guest_mode_return_neutral_empty_text(
    app: FastAPI,  # noqa: F811
    session: Session,
) -> None:
    save_manual(Repository(session), ManualGuest(True, T0 + timedelta(hours=8)), T0)
    session.flush()
    async with connect(app) as client:
        reads = [
            await client.read_resource(u) for u in ("hub://today", "hub://week", "hub://rules")
        ]
    for read in reads:
        assert getattr(read.contents[0], "text", None) == ""
