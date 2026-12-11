from homeserver.sources.gcal.client import _parse_series_instance


def test_series_instance_carries_the_title() -> None:
    item = {
        "id": "i1",
        "recurringEventId": "gym",
        "originalStartTime": {"dateTime": "2026-12-03T18:00:00+01:00"},
        "start": {"dateTime": "2026-12-03T18:00:00+01:00"},
        "summary": "Thursday Gym",
    }
    parsed = _parse_series_instance(item)
    assert parsed is not None and parsed.summary == "Thursday Gym"
    del item["summary"]
    parsed = _parse_series_instance(item)
    assert parsed is not None and parsed.summary is None
