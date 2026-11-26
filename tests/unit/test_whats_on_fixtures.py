"""Sanity checks that the hand-written What's on spike fixtures parse (no live calls)."""

import json
from datetime import datetime
from pathlib import Path

FIXTURES = Path(__file__).parent.parent / "fixtures" / "whats_on"


def test_skraaen_feed_parses() -> None:
    events = json.loads((FIXTURES / "skraaen_event_feed.json").read_text("utf-8"))
    assert len(events) == 2
    for e in events:
        assert e["event_title"]
        assert e["event_url"].startswith("https://")
        datetime.strptime(e["start"], "%Y-%m-%d %H:%M:%S")
    assert events[0]["min_price"] == "280"
