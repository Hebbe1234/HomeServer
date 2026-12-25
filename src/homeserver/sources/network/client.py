"""Client for the i4882 router's web UI (protocol notes: docs/router-source.md).

One run is: bootstrap a session, log in, read the connected devices, log out. Credentials, the
password hash and the CSRF token are never logged or put in error messages.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

TIMEOUT_SECONDS = 15.0
RETRY_DELAY_SECONDS = 20.0
# The i4882 (firmware 1.1.1) only answers the request with the page id and the menu path together.
CONNECTED_DEVICES_PAGE = "curpg=connecteddevices.info&curmenu=STATUS/CONNECTED_DEVICES"
FORCE_LOGOUT_CODES = {"2301", "2309"}

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class RouterError(Exception):
    """The router could not be read this run (message is safe to store and show)."""


class RouterShapeError(RouterError):
    """The router answered in an unexpected shape, e.g. after a firmware change."""


class RouterBusyError(RouterError):
    """Another admin session is open or the session was ended; the run is skipped."""


@dataclass(frozen=True)
class RouterDevice:
    mac: str  # lower case, colon separated
    ip: str
    hostname: str
    dhcp: bool


def password_hash(password: str) -> str:
    """The router's login hash: a 32-bit sdbm over the characters, sent as a decimal number."""
    h = 0
    for ch in password:
        h = (ord(ch) + (h << 6) + (h << 16) - h) & 0xFFFFFFFFFFFFFFFF
    return str(h & 0xFFFFFFFF)


def parse_devices(body: object) -> list[RouterDevice]:
    """Devices from a `connected_devices_resp` envelope; fails loudly on any other shape."""
    if not isinstance(body, dict) or body.get("resp_t") != "connected_devices_resp":
        raise RouterShapeError("router response is not connected_devices_resp (firmware change?)")
    resp = body.get("resp_body")
    bridges = resp.get("connDevices") if isinstance(resp, dict) else None
    if not isinstance(bridges, list):
        raise RouterShapeError("router response has no connDevices list (firmware change?)")
    devices: dict[str, RouterDevice] = {}
    for bridge in bridges:
        for port in _list(bridge, "devices"):
            for entry in _list(port, "device_list"):
                device = _device(entry)
                devices.setdefault(device.mac, device)
    return list(devices.values())


def _login_ok(envelope: dict[str, Any]) -> bool:
    body = envelope.get("resp_body")
    status = body.get("status") if isinstance(body, dict) else envelope.get("status")
    return envelope.get("resp_t") == "login_result" and str(status) == "1"


def _list(node: object, key: str) -> list[Any]:
    value = node.get(key) if isinstance(node, dict) else None
    if not isinstance(value, list):
        raise RouterShapeError(f"router response is missing '{key}' (firmware change?)")
    return value


def _device(entry: object) -> RouterDevice:
    if not isinstance(entry, dict):
        raise RouterShapeError("router device entry is not an object (firmware change?)")
    for key in ("ipv4_addr", "mac_addr", "hostname", "dhcp"):
        if not isinstance(entry.get(key), str):
            raise RouterShapeError(f"router device entry lacks '{key}' (firmware change?)")
    mac = entry["mac_addr"].strip().lower().replace("-", ":")
    if len(mac) != 17 or mac.count(":") != 5:
        raise RouterShapeError("router device entry has an unusable mac_addr (firmware change?)")
    return RouterDevice(mac, entry["ipv4_addr"], entry["hostname"], entry["dhcp"] == "1")


class RouterClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_delay: float = RETRY_DELAY_SECONDS,
    ) -> None:
        self._retry_delay = retry_delay
        self._base_url = base_url.rstrip("/")
        self._username = username
        self._password = password
        self._transport = transport

    async def list_devices(self) -> list[RouterDevice]:
        """One retry after a short pause: the first fetch after an app restart is often dropped or
        garbled by the router. A refused login or a busy session is not retried."""
        try:
            return await self._list_devices_once()
        except RouterBusyError:
            raise
        except RouterError as exc:
            logging.getLogger(__name__).warning("router fetch failed, retrying once: %s", exc)
            await asyncio.sleep(self._retry_delay)
            return await self._list_devices_once()

    async def _list_devices_once(self) -> list[RouterDevice]:
        async with httpx.AsyncClient(
            base_url=self._base_url, timeout=TIMEOUT_SECONDS, transport=self._transport
        ) as http:
            token = ""
            try:
                _, token = await self._post(http, "", "req=ping", "", check_session=False)
                login, token = await self._post(
                    http,
                    "",
                    f"req=log_in&username={self._username}&password={password_hash(self._password)}",
                    token,
                )
                try:
                    if not _login_ok(login):
                        raise RouterBusyError("router login was refused or another session is open")
                    body, token = await self._post(
                        http, CONNECTED_DEVICES_PAGE, "req=connected_devices_req", token
                    )
                    return parse_devices(body)
                finally:
                    await self._logout(http, token)
            except httpx.HTTPError as exc:
                raise RouterError(f"router request failed: {type(exc).__name__}") from None

    async def _logout(self, http: httpx.AsyncClient, token: str) -> None:
        try:
            await self._post(http, "", "req=log_out", token)
        except (httpx.HTTPError, RouterError):
            logging.getLogger(__name__).warning("router logout failed")

    async def _post(
        self,
        http: httpx.AsyncClient,
        prefix: str,
        req: str,
        token: str,
        check_session: bool = True,
    ) -> tuple[dict[str, Any], str]:
        headers = {
            "X-CSRF-Token": token,
            "X-CSRF-Cookie": http.cookies.get("CGISID") or "",
            # Without a form Content-Type the router answers with its HTML page, not JSON.
            "Content-Type": "application/x-www-form-urlencoded",
        }
        body = f"{prefix}&{req}&" if prefix else f"{req}&"
        response = await http.post("/index.cgi", content=body, headers=headers)
        response.raise_for_status()
        new_token = response.headers.get("X-CSRF-Token", token)
        try:
            data = json.loads(response.text) if response.text.strip() else {}
        except ValueError:
            raise RouterShapeError("router returned a non-JSON body (firmware change?)") from None
        if not isinstance(data, dict):
            raise RouterShapeError("router returned an unexpected body (firmware change?)")
        body_obj = data.get("resp_body")
        code = body_obj.get("errcode") if isinstance(body_obj, dict) else data.get("errcode")
        # The unauthenticated ping always answers 2301 ("only authorized user"): not a logout.
        if check_session and code in FORCE_LOGOUT_CODES:
            raise RouterBusyError(f"router ended the session (error {code})")
        return data, new_token
