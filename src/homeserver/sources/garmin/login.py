"""One-time Garmin login helper (run it on the laptop, then copy the token file to the server).

    uv run --extra garmin python -m homeserver.sources.garmin.login [--token-file PATH]

Prompts for email, password and (if enabled on the account) the MFA code, then writes the
token file with mode 600. Neither the password nor the token is ever printed.
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

from homeserver.sources.garmin.auth import write_token

DEFAULT_TOKEN_FILE = "~/.config/homeserver/garmin-token"  # noqa: S105 - a path, not a secret


def _prompt_mfa() -> str:
    return input("Garmin MFA code: ").strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Log in to Garmin Connect and store a token.")
    parser.add_argument(
        "--token-file",
        default=os.environ.get("HOMESERVER_GARMIN_TOKEN_FILE") or DEFAULT_TOKEN_FILE,
    )
    args = parser.parse_args(argv)
    path = Path(args.token_file).expanduser()
    try:
        from garminconnect import Garmin  # lazy: optional "garmin" extra
    except ImportError:
        print("python-garminconnect is missing: install the 'garmin' extra.", file=sys.stderr)
        return 1
    email = os.environ.get("HOMESERVER_GARMIN_EMAIL") or input("Garmin email: ").strip()
    password = os.environ.get("HOMESERVER_GARMIN_PASSWORD") or getpass.getpass("Garmin password: ")
    try:
        client = Garmin(email=email, password=password, prompt_mfa=_prompt_mfa)
        client.login()
        token = client.client.dumps()
    except Exception as exc:
        # The message may echo input, so report only the exception type.
        print(f"Garmin login failed ({type(exc).__name__}).", file=sys.stderr)
        return 1
    write_token(path, token)
    print(f"Token written to {path} (mode 600).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
