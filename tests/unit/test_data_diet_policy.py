from homeserver.sources.data_diet.policy import estimate_savings


def test_savings_scale_with_rows_removed() -> None:
    assert estimate_savings(rows=6, groups=2, old_bytes=600) == 400


def test_no_savings_when_nothing_collapses() -> None:
    assert estimate_savings(rows=0, groups=0, old_bytes=0) == 0
    assert estimate_savings(rows=3, groups=3, old_bytes=300) == 0
