from datetime import UTC, datetime, timedelta

from homeserver.taste import (
    MD_CAP_BYTES,
    TasteDecision,
    ThemeStat,
    render_taste_md,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def stat(theme: str, approved: int = 2, rejected: int = 1) -> ThemeStat:
    return ThemeStat(theme, approved, rejected, 0, 0, approved / (approved + rejected), False)


def decision(n: int, outcome: str = "approved", quote: str | None = None, themes=("money",)):
    return TasteDecision(n, f"idea {n}", outcome, list(themes), 3, quote, T0 + timedelta(days=n))


def test_empty_says_no_data_yet() -> None:
    assert "no data yet" in render_taste_md([], [])


def test_section_per_theme_with_quote_and_newest_first() -> None:
    md = render_taste_md(
        [stat("money"), stat("weather")],
        [decision(1, "rejected", "too fancy"), decision(2, "approved", "nice")],
    )
    assert "## money" in md and "## weather" in md
    assert '#1 rejected after 3d: idea 1 - "too fancy"' in md
    assert md.index("#2 approved") < md.index("#1 rejected")
    assert "approval 67%" in md


def test_waiting_not_listed_and_few_flag() -> None:
    few = ThemeStat("money", 0, 0, 0, 1, None, True)
    md = render_taste_md([few], [decision(5, "waiting")])
    assert "#5" not in md
    assert "approval n/a (too few samples)" in md


def test_cap_cuts_at_line_boundary() -> None:
    themes = [f"theme{i}" for i in range(60)]
    decisions = [decision(i, quote="q" * 200, themes=(themes[i % 60],)) for i in range(300)]
    md = render_taste_md([stat(t) for t in themes], decisions)
    assert len(md.encode()) <= MD_CAP_BYTES
    assert md.endswith("\n") and md.startswith("# Taste ledger")


def test_parse_reason_reads_the_structured_line() -> None:
    from homeserver.taste import parse_reason

    assert parse_reason("reason: too-creepy") == "too-creepy"
    assert parse_reason("not now\nReason: Later  ") == "later"
    assert parse_reason("not now reason: later") == "later"  # stored quotes are one line
    assert parse_reason("no structured line") is None
    assert parse_reason(None) is None
    assert parse_reason("reason: made-up") is None


def test_reasons_are_counted_per_theme_next_to_the_rate() -> None:
    md = render_taste_md(
        [stat("health", 1, 3)],
        [
            decision(1, "rejected", "reason: too-creepy", ("health",)),
            decision(2, "rejected", "reason: too-creepy", ("health",)),
            decision(3, "rejected", "reason: too-big", ("health",)),
            decision(4, "approved", "reason: utility", ("health",)),
            decision(5, "rejected", "no reason given", ("health",)),
        ],
    )
    assert "reasons: too-creepy 2, too-big 1, utility 1" in md


def test_no_reasons_line_without_reasons() -> None:
    md = render_taste_md([stat("money")], [decision(1, "rejected", "nope")])
    assert "reasons:" not in md


def test_approved_rows_carry_used_verdict_and_default_dash() -> None:
    kept = TasteDecision(1, "idea 1", "approved", ["money"], 3, None, T0, "keep")
    md = render_taste_md([stat("money")], [kept, decision(2, "approved"), decision(3, "rejected")])
    assert "#1 approved after 3d: idea 1 [used: keep]" in md
    assert "#2 approved after 3d: idea 2 [used: -]" in md
    assert "#3 rejected after 3d: idea 3\n" in md
