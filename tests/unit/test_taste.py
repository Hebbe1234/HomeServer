from datetime import UTC, datetime

from homeserver.taste import (
    TasteIssue,
    TasteRow,
    classify_outcome,
    days_waited,
    tag_themes,
    theme_stats,
)

T0 = datetime(2026, 11, 1, 8, tzinfo=UTC)
T1 = datetime(2026, 11, 11, 8, tzinfo=UTC)


def _issue(
    labels: list[str] | None = None,
    state: str = "open",
    reason: str | None = None,
    closed: datetime | None = None,
    title: str = "t",
    body: str = "",
) -> TasteIssue:
    return TasteIssue(
        number=1,
        title=title,
        body=body,
        state=state,
        state_reason=reason,
        labels=labels or ["idea"],
        created_at=T0,
        closed_at=closed,
        owner_quote=None,
    )


def test_open_agent_generated_is_waiting() -> None:
    assert classify_outcome(_issue(["idea", "agent-generated"])) == "waiting"


def test_open_parked_is_parked() -> None:
    assert classify_outcome(_issue(["idea", "parked"])) == "parked"


def test_open_without_agent_label_is_approved() -> None:
    assert classify_outcome(_issue(["idea"])) == "approved"
    assert classify_outcome(_issue(["idea", "auto-breakdown"])) == "approved"


def test_closed_completed_is_approved_and_not_planned_rejected() -> None:
    assert classify_outcome(_issue(state="closed", reason="completed", closed=T1)) == "approved"
    assert classify_outcome(_issue(state="closed", reason="not_planned", closed=T1)) == "rejected"
    assert classify_outcome(_issue(["idea", "wontfix"], state="closed", closed=T1)) == "rejected"


def test_days_waited() -> None:
    assert days_waited(_issue(state="closed", closed=T1), T1) == 10
    assert days_waited(_issue(), datetime(2026, 11, 4, 9, tzinfo=UTC)) == 3


def test_tag_themes_keywords_and_fallback() -> None:
    assert "weather" in tag_themes("Rain radar on the Day screen", "")
    assert "money" in tag_themes("Budget alert", "YNAB overspend")
    assert tag_themes("Zzz", "qqq") == ["other"]
    assert tag_themes("Sleep and Garmin", "") == sorted(tag_themes("Sleep and Garmin", ""))


def _row(themes: list[str], outcome: str, struck: bool = False) -> TasteRow:
    return TasteRow(themes=themes, outcome=outcome, struck=struck)


def test_theme_stats_counts_rate_and_too_few() -> None:
    rows = [
        _row(["a"], "approved"),
        _row(["a"], "approved"),
        _row(["a"], "rejected"),
        _row(["a", "b"], "parked"),
        _row(["b"], "waiting"),
    ]
    stats = {s.theme: s for s in theme_stats(rows)}
    a = stats["a"]
    assert (a.approved, a.rejected, a.parked, a.waiting) == (2, 1, 1, 0)
    assert a.approval_rate == 2 / 3
    assert a.too_few is False
    b = stats["b"]
    assert (b.parked, b.waiting) == (1, 1)
    assert b.approval_rate is None
    assert b.too_few is True


def test_theme_stats_skips_struck_rows() -> None:
    rows = [_row(["a"], "approved"), _row(["a"], "rejected", struck=True)]
    (stat,) = theme_stats(rows)
    assert (stat.approved, stat.rejected) == (1, 0)
    assert theme_stats([_row(["a"], "approved", struck=True)]) == []
