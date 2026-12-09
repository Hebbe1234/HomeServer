from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from homeserver.pruning import build_pruning_review
from homeserver.store.models import SourceRunRow
from homeserver.store.repo import Repository

TODAY = date(2026, 12, 9)
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def add_runs(session: Session, source: str, n: int, failed: int, days_back: int = 80) -> None:
    for i in range(n):
        session.add(
            SourceRunRow(
                source=source,
                started_at=NOW - timedelta(days=days_back) + timedelta(hours=i * 20),
                ok=i >= failed,
                records=0 if i < failed else 2,
            )
        )
    session.flush()


def call(repo: Repository, tool: str, sources: list[str], at: datetime = NOW) -> None:
    repo.record_mcp_call(
        at,
        principal_kind="token",
        token_name="t",  # noqa: S106
        tool=tool,
        sensitivity="public",
        sources=sources,
        rows=1,
        size=1,
        duration_ms=1,
        args_hash="x" * 64,
        ok=True,
    )


def by_name(out: dict[str, object]) -> dict[tuple[str, str], dict[str, object]]:
    return {(r["kind"], r["name"]): r for r in out["rows"]}  # type: ignore[attr-defined,index]


def test_rollup_and_verdicts(session: Session) -> None:
    repo = Repository(session)
    add_runs(session, "scrapey", 60, failed=45)  # unused and failing
    add_runs(session, "weather", 60, failed=1)
    add_runs(session, "baby", 5, failed=5, days_back=3)  # too young
    add_runs(session, "backup", 60, failed=60)  # exempt
    call(repo, "get_weather", ["weather"])
    call(repo, "get_weather_unusual", ["weather", "climate"])
    call(repo, "get_weather", ["weather"], at=NOW - timedelta(days=120))  # outside the window
    repo.add_ui_events({(TODAY - timedelta(days=d), "fuel", "view", "dev"): 3 for d in range(40)})
    repo.add_ui_events({(TODAY - timedelta(days=d), "day", "view", "dev"): 3 for d in range(40)})
    repo.add_ui_events({(TODAY, "day", "tap", "dev"): 1})
    session.flush()

    rows = by_name(build_pruning_review(repo, TODAY))

    scrapey = rows[("source", "scrapey")]
    assert (scrapey["verdict"], scrapey["runs"], scrapey["failed_runs"]) == ("retire", 60, 45)
    assert scrapey["rows_stored"] == 30
    weather = rows[("source", "weather")]
    assert (weather["uses"], weather["verdict"]) == (2, "keep")
    assert rows[("source", "climate")]["uses"] == 1
    assert rows[("source", "climate")]["reason"] == "not enough data"
    assert rows[("source", "baby")]["reason"] == "not enough data"
    assert rows[("source", "backup")]["reason"] == "exempt"
    assert rows[("screen", "fuel")]["verdict"] == "mute"
    assert rows[("screen", "day")]["verdict"] == "keep"
    first = build_pruning_review(repo, TODAY)["rows"][0]  # type: ignore[index]
    assert first["verdict"] == "retire"


def test_backfill_runs_do_not_count(session: Session) -> None:
    repo = Repository(session)
    session.add(SourceRunRow(source="gap", started_at=NOW, ok=False, backfill=True))
    session.flush()
    assert ("source", "gap") not in by_name(build_pruning_review(repo, TODAY))


def test_empty_hub(session: Session) -> None:
    assert build_pruning_review(Repository(session), TODAY)["rows"] == []
