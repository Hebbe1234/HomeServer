from homeserver.wish_log import classify, normalise_term


def test_exception_is_error() -> None:
    assert classify(None, error=True) == "error"


def test_ok_false_is_error() -> None:
    assert classify({"ok": False, "reason": "x"}) == "error"


def test_empty_values() -> None:
    for value in (None, [], {}, "", {"result": []}, {"result": None}):
        assert classify(value) == "empty", value


def test_no_data_markers_are_empty() -> None:
    assert classify({"available": False, "reason": "no weather data yet"}) == "empty"
    assert classify({"status": "no data"}) == "empty"
    assert classify({"total": 0, "groups": []}) == "empty"


def test_stale_flag() -> None:
    assert classify({"temperature_c": 3, "stale": True}) == "stale"
    assert classify({"result": [{"stale": True}]}) == "ok"  # only the top level counts


def test_ok() -> None:
    assert classify({"temperature_c": 3, "stale": False}) == "ok"
    assert classify({"result": [1]}) == "ok"
    assert classify({"ok": True, "n": 1}) == "ok"


def test_normalise_term() -> None:
    assert normalise_term("  Kunst   MUSEUM ") == "kunst museum"
    assert normalise_term("x" * 500) == "x" * 80
    assert normalise_term("   ") is None
    assert normalise_term(None) is None
