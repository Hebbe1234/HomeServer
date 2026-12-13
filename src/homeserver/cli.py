"""The `homeserver` command: dispatches to the `cast`, `token` and backfill groups."""

import sys

from homeserver import cast_cli, data_diet_cli, tap_cli, token_cli
from homeserver.sources.gcal import backfill
from homeserver.sources.nature import backfill as nature_backfill

USAGE = "usage: homeserver {cast,token,tap,data-diet,backfill-calendar,backfill-nature} ..."


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "token":
        return token_cli.main(args[1:])
    if args and args[0] == "tap":
        return tap_cli.main(args[1:])
    if args and args[0] == "data-diet":
        return data_diet_cli.main(args[1:])
    if args and args[0] == "backfill-calendar":
        return backfill.main(args[1:])
    if args and args[0] == "backfill-nature":
        return nature_backfill.main(args[1:])
    if args and args[0] == "cast":
        return cast_cli.main(args)
    print(USAGE, file=sys.stderr)
    return 2


def entrypoint() -> None:
    sys.exit(main())
