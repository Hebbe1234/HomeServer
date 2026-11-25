"""Sanity checks that the hand-written What's on spike fixtures parse (no live calls)."""

import json
import re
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


def test_nordisk_film_program_parses() -> None:
    html = (FIXTURES / "nordisk_film_program.html").read_text("utf-8")
    day = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})"', html)
    assert day is not None
    times = re.findall(r'<div class="time"><div>\s*(\d{2})\.(\d{2})\s*</div>', html)
    versions = re.findall(r'<div class="version">\s*([^<]+?)\s*</div>', html)
    links = re.findall(r'href="(https://[^"]+/screening/[^"]+)"', html)
    assert len(times) == len(versions) == len(links) == 2
    start = datetime.fromisoformat(f"{day.group(1)}T{times[1][0]}:{times[1][1]}")
    assert start == datetime(2030, 1, 10, 18, 15)
    assert "3D" in versions[1]
