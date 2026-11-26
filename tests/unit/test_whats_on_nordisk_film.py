from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.nordisk_film import (
    CINEMAS,
    AdapterError,
    NordiskFilmAdapter,
    parse_program,
)

CPH = ZoneInfo("Europe/Copenhagen")
HTML = (
    Path(__file__).parents[1] / "fixtures" / "whats_on" / "nordisk_film_program.html"
).read_text("utf-8")


def test_parses_one_film_event_per_screening_with_venue_from_the_page() -> None:
    events = parse_program(HTML, CPH)
    assert len(events) == 5
    assert {e.kind for e in events} == {"film"}
    first = events[0]
    assert first.title == "Example Film & Friends"
    assert first.venue == "Aalborg Kennedy"
    assert first.start == datetime(2030, 1, 10, 11, 30, tzinfo=CPH)
    assert first.url == "https://cinema.example/screening/924/aaaa"
    assert first.provider == "nordisk_film"
    assert first.own_link is True
    assert first.price is None
    assert first.extra["room"] == "Bio 1"
    assert events[-1].venue == "Aalborg City Syd"


def test_version_gives_three_d_and_language() -> None:
    events = parse_program(HTML, CPH)
    assert (events[0].three_d, events[0].language) == (False, "Eng. tale")
    assert (events[1].three_d, events[1].language) == (True, "Dansk tale")
    assert events[2].language == "Eng. tale, Dansk tekst"
    assert events[2].start == datetime(2030, 1, 11, 20, 0, tzinfo=CPH)
    assert events[3].language == "Dansk tale"
    assert events[3].extra["tags"] == ["Forpremiere"]
    assert (events[4].three_d, events[4].language) == (False, None)


@pytest.mark.parametrize(
    "html",
    [
        "<html><body>Vælg din by</body></html>",
        HTML.replace('class="time"', 'class="tid"'),
        HTML.replace('<time datetime="2030-01-10">', "<time>", 1),
        HTML.replace("\n11.30\n", "\nsoon\n", 1),
        HTML.replace('<h2 class="node-title">', "<h2>").replace("field--name-title", "x"),
    ],
)
def test_layout_change_raises_and_returns_nothing(html: str) -> None:
    with pytest.raises(AdapterError):
        parse_program(html, CPH)


async def test_fetches_each_cinema_page_once_and_never_showtime_paths() -> None:
    with respx.mock:
        routes = [
            respx.get(url).mock(return_value=httpx.Response(200, text=HTML)) for url in CINEMAS
        ]
        async with httpx.AsyncClient() as client:
            events = await NordiskFilmAdapter(CPH).fetch(client)
    assert all(r.call_count == 1 for r in routes)
    assert len(events) == 5 * len(CINEMAS)
    assert all("/biografer/" in u for u in CINEMAS)


async def test_http_error_is_a_clear_secret_free_adapter_error() -> None:
    with respx.mock:
        respx.get(CINEMAS[0]).mock(return_value=httpx.Response(503))
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterError, match="HTTP 503"):
                await NordiskFilmAdapter(CPH).fetch(client)


async def test_one_failing_cinema_means_no_events_at_all() -> None:
    with respx.mock:
        respx.get(CINEMAS[0]).mock(return_value=httpx.Response(200, text=HTML))
        respx.get(CINEMAS[1]).mock(return_value=httpx.Response(200, text="<p>blocked</p>"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterError):
                await NordiskFilmAdapter(CPH).fetch(client)


def test_runs_at_most_once_a_day() -> None:
    assert NordiskFilmAdapter(CPH).min_interval_minutes == 1440
