"""`homeserver cast show|quit "<friendly name>"`: start or stop the Day screen on a Cast display.

`pychromecast` is an optional dependency (extra `cast`) and is imported only when a command runs.
"""

import argparse
import importlib
import sys
import time
from typing import Any

from homeserver.core.config import Settings, get_settings

START_TIMEOUT_S = 20.0
DISCOVERY_TIMEOUT_S = 8.0
CAST_PORT = 8009


class CastError(Exception):
    """A readable failure to print and exit non-zero with."""


def _load() -> Any:
    try:
        return importlib.import_module("pychromecast")
    except ImportError as exc:
        raise CastError("pychromecast is not installed: run `uv sync --extra cast`") from exc


def _from_host(module: Any, name: str, host: str) -> Any:
    return module.get_chromecast_from_host((host, CAST_PORT, None, None, name))


def _find(module: Any, name: str, devices: dict[str, str]) -> Any:
    casts, browser = module.get_listed_chromecasts(
        friendly_names=[name], timeout=DISCOVERY_TIMEOUT_S
    )
    browser.stop_discovery()
    if casts:
        return casts[0]
    host = devices.get(name)
    if host:
        return _from_host(module, name, host)
    raise CastError(
        f'device "{name}" not found on the network (and no host in HOMESERVER_CAST_DEVICES)'
    )


def _show(cast: Any, app_id: str) -> None:
    cast.wait(timeout=10)
    cast.start_app(app_id)
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        if cast.app_id == app_id:
            return
        time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))
    raise CastError(
        f"app {app_id} did not start on the device. An unapproved app (not published or the "
        "device not registered as a test device) is accepted but never starts."
    )


def run(action: str, name: str, settings: Settings) -> None:
    app_id = settings.cast_app_id
    if action == "show" and not app_id:
        raise CastError("HOMESERVER_CAST_APP_ID is not set")
    module = _load()
    cast = _find(module, name, settings.cast_device_hosts())
    try:
        if action == "show" and app_id:
            _show(cast, app_id)
        else:
            cast.wait(timeout=10)
            cast.quit_app()
    finally:
        cast.disconnect()


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(prog="homeserver")
    sub = parser.add_subparsers(dest="group", required=True).add_parser("cast")
    actions = sub.add_subparsers(dest="action", required=True)
    for action in ("show", "quit"):
        actions.add_parser(action).add_argument("name", help="the device's friendly name")
    args = parser.parse_args(argv)
    try:
        run(args.action, args.name, settings or get_settings())
    except CastError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f'{args.action}: ok ("{args.name}")')
    return 0


def entrypoint() -> None:
    sys.exit(main())
