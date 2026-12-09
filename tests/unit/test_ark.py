import json
from pathlib import Path

import httpx
import pytest
import respx

from homeserver import ark
from homeserver.ark import ark_link

FIXTURES = Path(__file__).parent.parent / "fixtures" / "ark"
BASE = "http://kiwix:8080"
SUGGEST = f"{BASE}/suggest"


def _fx(name: str) -> list[object]:
    data: list[object] = json.loads((FIXTURES / name).read_text())
    return data


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    ark.clear_cache()


@respx.mock
def test_known_title_resolves_to_article_url() -> None:
    route = respx.get(SUGGEST).respond(json=_fx("suggest_aalborg.json"))
    assert ark_link(BASE, "Aalborg", "da") == f"{BASE}/content/wikipedia_da_all_maxi/Aalborg"
    params = route.calls[0].request.url.params
    assert params["content"] == "wikipedia_da_all_maxi" and params["term"] == "Aalborg"


@respx.mock
def test_exact_match_is_case_insensitive_and_beats_rank() -> None:
    respx.get(SUGGEST).respond(json=list(reversed(_fx("suggest_aalborg.json"))))
    assert ark_link(BASE, "aalborg", "da") == f"{BASE}/content/wikipedia_da_all_maxi/Aalborg"


@respx.mock
def test_top_suggestion_used_when_normalised_title_equals_query() -> None:
    respx.get(SUGGEST).respond(
        json=[{"value": "Ålborg", "label": "Ålborg", "kind": "path", "path": "Ålborg"}]
    )
    assert ark_link(BASE, "  ÅLBORG ", "da") == f"{BASE}/content/wikipedia_da_all_maxi/%C3%85lborg"


@respx.mock
def test_disambiguation_like_loose_match_gives_none() -> None:
    respx.get(SUGGEST).respond(json=_fx("suggest_mercury.json"))
    assert ark_link(BASE, "Mercury", "en") is None


@respx.mock
def test_pattern_entry_is_never_a_hit() -> None:
    respx.get(SUGGEST).respond(json=[_fx("suggest_mercury.json")[2]])
    assert ark_link(BASE, "containing 'mercury'...", "en") is None


@respx.mock
def test_empty_result_gives_none() -> None:
    respx.get(SUGGEST).respond(json=[])
    assert ark_link(BASE, "Nothing", "da") is None


@respx.mock
def test_server_error_gives_none_is_not_cached_and_backs_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr(ark, "_now", lambda: now[0])
    route = respx.get(SUGGEST).respond(500)
    assert ark_link(BASE, "Aalborg", "da") is None
    assert ark_link(BASE, "Odense", "da") is None  # inside the cooldown: no second call
    assert route.call_count == 1
    route.respond(json=_fx("suggest_aalborg.json"))
    now[0] += ark.COOLDOWN_SECONDS + 1
    assert ark_link(BASE, "Aalborg", "da") is not None


@respx.mock
def test_timeout_and_garbage_give_none() -> None:
    respx.get(SUGGEST).mock(side_effect=httpx.ConnectTimeout("slow"))
    assert ark_link(BASE, "Aalborg", "da") is None
    ark.clear_cache()
    respx.get(SUGGEST).respond(text="<html>nope</html>")
    assert ark_link(BASE, "Aalborg", "da") is None


@respx.mock
def test_result_is_cached_for_24_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(ark, "_now", lambda: now[0])
    route = respx.get(SUGGEST).respond(json=_fx("suggest_aalborg.json"))
    first = ark_link(BASE, "Aalborg", "da")
    assert ark_link(BASE, "AALBORG", "da") == first
    assert route.call_count == 1
    now[0] += 24 * 3600 + 1
    ark_link(BASE, "Aalborg", "da")
    assert route.call_count == 2


@respx.mock
def test_a_miss_is_cached_too() -> None:
    route = respx.get(SUGGEST).respond(json=[])
    assert ark_link(BASE, "Nothing", "da") is None
    assert ark_link(BASE, "Nothing", "da") is None
    assert route.call_count == 1


@respx.mock
def test_off_makes_no_network_call() -> None:
    route = respx.get(SUGGEST).respond(json=_fx("suggest_aalborg.json"))
    assert ark_link(None, "Aalborg", "da") is None
    assert ark_link("", "Aalborg", "da") is None
    assert ark_link(BASE, "  ", "da") is None
    assert route.call_count == 0
