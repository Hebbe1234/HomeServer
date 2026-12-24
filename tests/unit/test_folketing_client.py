from datetime import date, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.folketing.client import (
    SAG_URL,
    VOTE_URL,
    FolketingFetchError,
    fetch_bills,
    fetch_votes,
)

SINCE = datetime(2026, 12, 1)
TODAY = date(2026, 12, 20)


def sag(sag_id: int, **extra: Any) -> dict[str, Any]:
    return {
        "id": sag_id,
        "titel": f"Forslag til lov nr {sag_id}",
        "resume": "Om elafgift.",
        "nummer": f"L {sag_id}",
        "statusid": 11,
        "Sagsstatus": {"status": "Anmeldt"},
        "afstemningskonklusion": "",
        "opdateringsdato": "2026-12-18T08:46:45.713",
        "Sagstrin": [],
        **extra,
    }


def step(title: str, day: str) -> dict[str, Any]:
    return {"titel": title, "dato": f"{day}T00:00:00"}


async def no_sleep(_: float) -> None:
    return None


@respx.mock
async def test_bill_fields_parse() -> None:
    body = {
        "value": [
            sag(
                7,
                afstemningskonklusion="Forslaget er vedtaget.",
                Sagstrin=[
                    step("1. behandling", "2026-12-10"),
                    step("2. behandling", "2026-12-22"),
                    step("3. behandling", "2026-12-18"),
                    step("Betænkning", "2026-12-30"),
                ],
            )
        ]
    }
    route = respx.get(SAG_URL).mock(return_value=httpx.Response(200, json=body))
    async with httpx.AsyncClient() as client:
        bills = await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)
    [bill] = bills
    assert (bill.id, bill.number, bill.title, bill.summary) == (
        7,
        "L 7",
        "Forslag til lov nr 7",
        "Om elafgift.",
    )
    assert (bill.status_id, bill.status) == (11, "Anmeldt")
    assert bill.vote_conclusion == "Forslaget er vedtaget."
    assert bill.next_vote == date(2026, 12, 22)  # earliest future 'behandling' step
    assert bill.updated == datetime(2026, 12, 18, 8, 46, 45, 713000)
    params = route.calls[0].request.url.params
    assert "opdateringsdato gt datetime'2026-12-01T00:00:00'" in params["$filter"]
    assert params["$format"] == "json"


@respx.mock
async def test_bill_without_future_vote_or_with_null_fields() -> None:
    item = sag(8, resume=None, afstemningskonklusion=None, Sagsstatus=None)
    respx.get(SAG_URL).mock(return_value=httpx.Response(200, json={"value": [item]}))
    async with httpx.AsyncClient() as client:
        [bill] = await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)
    assert bill.next_vote is None
    assert (bill.summary, bill.status, bill.vote_conclusion) == ("", "", "")


@respx.mock
async def test_paging_stops_at_last_page_and_pauses_between_pages() -> None:
    pages = [
        {"value": [sag(1), sag(2)]},
        {"value": [sag(3)]},
    ]
    route = respx.get(SAG_URL).mock(side_effect=[httpx.Response(200, json=p) for p in pages])
    pauses: list[float] = []

    async def record(seconds: float) -> None:
        pauses.append(seconds)

    async with httpx.AsyncClient() as client:
        bills = await fetch_bills(client, SINCE, TODAY, page_size=2, sleep=record)
    assert [b.id for b in bills] == [1, 2, 3]
    assert route.call_count == 2
    assert [c.request.url.params["$skip"] for c in route.calls] == ["0", "2"]
    assert pauses == [1.0]


@respx.mock
async def test_malformed_items_are_skipped() -> None:
    body = {"value": [{"id": "x"}, "junk", sag(5)]}
    respx.get(SAG_URL).mock(return_value=httpx.Response(200, json=body))
    async with httpx.AsyncClient() as client:
        bills = await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)
    assert [b.id for b in bills] == [5]


@respx.mock
async def test_votes_parse() -> None:
    body = {
        "value": [
            {
                "id": 10722,
                "nummer": 173,
                "konklusion": "Forslaget er vedtaget.",
                "vedtaget": True,
                "sagstrinid": 276951,
                "opdateringsdato": "2026-12-18T08:46:45.713",
            },
            {
                "id": 1,
                "konklusion": None,
                "vedtaget": None,
                "sagstrinid": None,
                "opdateringsdato": "2026-12-18T08:46:45",
            },
        ]
    }
    respx.get(VOTE_URL).mock(return_value=httpx.Response(200, json=body))
    async with httpx.AsyncClient() as client:
        votes = await fetch_votes(client, SINCE, sleep=no_sleep)
    assert [v.id for v in votes] == [10722, 1]
    assert votes[0].conclusion == "Forslaget er vedtaget."
    assert votes[0].passed is True
    assert votes[0].step_id == 276951
    assert votes[1].conclusion == "" and votes[1].passed is None and votes[1].step_id is None


@respx.mock
@pytest.mark.parametrize("status", [500, 503])
async def test_5xx_raises_clear_error(status: int) -> None:
    respx.get(SAG_URL).mock(return_value=httpx.Response(status))
    async with httpx.AsyncClient() as client:
        with pytest.raises(FolketingFetchError, match=f"HTTP {status}"):
            await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)


@respx.mock
async def test_network_error_and_bad_body_raise() -> None:
    respx.get(SAG_URL).mock(side_effect=httpx.ConnectError("boom"))
    async with httpx.AsyncClient() as client:
        with pytest.raises(FolketingFetchError, match="ConnectError"):
            await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)
    respx.get(SAG_URL).mock(return_value=httpx.Response(200, text="<html>nope</html>"))
    async with httpx.AsyncClient() as client:
        with pytest.raises(FolketingFetchError, match="non-JSON"):
            await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)
    respx.get(SAG_URL).mock(return_value=httpx.Response(200, json={"nope": []}))
    async with httpx.AsyncClient() as client:
        with pytest.raises(FolketingFetchError, match="value"):
            await fetch_bills(client, SINCE, TODAY, sleep=no_sleep)
