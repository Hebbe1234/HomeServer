import json
from pathlib import Path

import httpx
import pytest

from homeserver.sources.network.client import (
    RouterBusyError,
    RouterClient,
    RouterError,
    RouterShapeError,
    parse_devices,
    password_hash,
)

FIXTURE = json.loads(
    (
        Path(__file__).parent.parent / "fixtures" / "router" / "connected_devices_resp.json"
    ).read_text()
)
SECRET = "hunter2-test"  # noqa: S105


def test_password_hash_is_the_32_bit_sdbm_decimal() -> None:
    assert password_hash("") == "0"
    assert password_hash("a") == "97"
    assert password_hash("ab") == str((98 + (97 << 6) + (97 << 16) - 97) & 0xFFFFFFFF)
    assert password_hash(SECRET).isdigit()


def test_parse_devices_reads_every_port_and_lowercases_macs() -> None:
    devices = parse_devices(FIXTURE)
    assert [d.mac for d in devices] == [
        "02:00:00:00:00:01",
        "02:00:00:00:00:02",
        "02:00:00:00:00:03",
    ]
    assert devices[0].hostname == "example-desktop" and devices[0].dhcp is True
    assert devices[2].hostname == "" and devices[2].dhcp is False


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.update(resp_t="something_else"),
        lambda b: b["resp_body"].pop("connDevices"),
        lambda b: b["resp_body"]["connDevices"][0]["devices"][0]["device_list"][0].pop("mac_addr"),
        lambda b: b["resp_body"]["connDevices"][0]["devices"][0].pop("device_list"),
        lambda b: b["resp_body"]["connDevices"][0]["devices"][0]["device_list"][0].update(
            mac_addr="nonsense"
        ),
    ],
)
def test_parse_devices_fails_loudly_on_a_wrong_shape(mutate) -> None:  # type: ignore[no-untyped-def]
    body = json.loads(json.dumps(FIXTURE))
    mutate(body)
    with pytest.raises(RouterShapeError, match="firmware change"):
        parse_devices(body)


def _router(
    login_status: str = "1", seen: list[str] | None = None, drop_first: bool = False
) -> RouterClient:
    calls = seen if seen is not None else []
    dropped = [not drop_first]

    def handler(request: httpx.Request) -> httpx.Response:
        if not dropped[0]:
            dropped[0] = True
            raise httpx.ReadError("connection dropped")
        body = request.content.decode()
        calls.append(body)
        # The router answers with its HTML page unless a form Content-Type is sent.
        assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
        headers = {"X-CSRF-Token": "tok", "Set-Cookie": "CGISID=sid; Path=/"}
        if "req=log_in" in body:
            assert request.headers["X-CSRF-Token"] == "tok"
            payload = {"resp_t": "login_result", "resp_body": {"status": login_status}}
        elif "req=connected_devices_req" in body:
            # the i4882 only knows the request with the page id AND the menu path
            assert "curpg=connecteddevices.info&curmenu=STATUS/CONNECTED_DEVICES&" in body
            payload = FIXTURE
        elif "req=log_out" in body:
            payload = {"resp_t": "logout_ok"}
        else:  # the real router answers an unauthenticated ping with error 2301
            payload = {"logged": "0", "resp_t": "error", "resp_body": {"errcode": "2301"}}
        return httpx.Response(200, json=payload, headers=headers)

    return RouterClient(
        "http://router.test", "reader", SECRET, httpx.MockTransport(handler), retry_delay=0
    )


async def test_list_devices_logs_in_reads_and_logs_out() -> None:
    calls: list[str] = []
    devices = await _router(seen=calls).list_devices()
    assert len(devices) == 3
    assert [c.split("req=")[1].split("&")[0] for c in calls] == [
        "ping",
        "log_in",
        "connected_devices_req",
        "log_out",
    ]
    assert f"password={password_hash(SECRET)}" in calls[1]
    assert SECRET not in "".join(calls)


async def test_refused_login_skips_the_run_without_leaking_secrets() -> None:
    with pytest.raises(RouterBusyError) as err:
        await _router(login_status="0").list_devices()
    assert SECRET not in str(err.value) and password_hash(SECRET) not in str(err.value)


async def test_forced_logout_code_means_busy() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"resp_t": "error", "resp_body": {"errcode": "2309"}})

    client = RouterClient("http://router.test", "u", "p", httpx.MockTransport(handler))
    with pytest.raises(RouterBusyError):
        await client.list_devices()


async def test_http_failure_is_a_clean_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to 10.0.0.1")

    client = RouterClient(
        "http://router.test", "u", "p", httpx.MockTransport(handler), retry_delay=0
    )
    with pytest.raises(RouterError, match="ConnectError"):
        await client.list_devices()


async def test_one_transient_failure_after_startup_is_retried() -> None:
    # Seen live twice (2026-12-25): the first fetch after an app restart got a ReadError or a
    # non-JSON body, and every later fetch worked.
    client = _router(drop_first=True)
    assert len(await client.list_devices()) == 3


async def test_a_second_failure_is_raised() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadError("connection dropped")

    client = RouterClient(
        "http://router.test", "u", "p", httpx.MockTransport(handler), retry_delay=0
    )
    with pytest.raises(RouterError, match="ReadError"):
        await client.list_devices()
    assert calls == 2


async def test_a_refused_login_is_not_retried() -> None:
    seen: list[str] = []
    client = _router(login_status="0", seen=seen)
    with pytest.raises(RouterBusyError):
        await client.list_devices()
    assert [c.split("req=")[1].split("&")[0] for c in seen].count("log_in") == 1
