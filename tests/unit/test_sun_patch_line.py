from datetime import UTC, datetime

from homeserver.sun_patch_today import SunPatch, SunPatchResult, sun_patch_line

TZ = "Europe/Copenhagen"
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)  # 10:00 in Copenhagen


def patch(
    start: tuple[int, int],
    end: tuple[int, int],
    free: tuple[int, int, int, int] | None = None,
    window: str = "kitchen",
) -> SunPatch:
    """UTC clock times of 9 December 2026; `free` is (from h, from m, until h, until m)."""

    def at(h: int, m: int) -> datetime:
        return datetime(2026, 12, 9, h, m, tzinfo=UTC)

    a, b = at(*start), at(*end)
    return SunPatch(
        window=window,
        starts_at=a,
        ends_at=b,
        minutes=int((b - a).total_seconds() / 60),
        free=free is not None,
        free_minutes=int((at(free[2], free[3]) - at(free[0], free[1])).total_seconds() / 60)
        if free
        else 0,
        free_from=at(free[0], free[1]) if free else None,
        free_until=at(free[2], free[3]) if free else None,
    )


def line(*patches: SunPatch, status: str = "ok") -> str | None:
    return sun_patch_line(SunPatchResult(status, list(patches)), NOW, TZ)  # type: ignore[arg-type]


def test_free_patch_gives_one_line_with_the_free_stretch() -> None:
    text = line(patch((10, 20), (13, 5), free=(11, 0, 12, 0)))
    assert text == (
        "Sun in the kitchen 11:20-14:05, clear sky. "
        "Your calendar is free 12:00-13:00: coffee in the sun?"
    )


def test_busy_calendar_gives_no_line() -> None:
    assert line(patch((10, 20), (13, 5))) is None


def test_short_patch_gives_no_line() -> None:
    assert line(patch((10, 0), (10, 15), free=(10, 0, 10, 15))) is None


def test_grey_day_or_feature_off_gives_no_line() -> None:
    assert line(status="none") is None
    assert line(status="off") is None
    assert line(status="unknown") is None


def test_patch_already_over_gives_no_line() -> None:
    assert line(patch((6, 0), (8, 0), free=(6, 0, 8, 0))) is None


def test_earliest_free_patch_wins() -> None:
    text = line(
        patch((11, 0), (12, 0), free=(11, 0, 12, 0), window="balcony"),
        patch((9, 30), (10, 30), free=(9, 30, 10, 30), window="kitchen"),
    )
    assert text is not None and text.startswith("Sun in the kitchen")
