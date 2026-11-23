import logging

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def parse_level(name: str) -> int:
    level = logging.getLevelNamesMapping().get(name.strip().upper())
    if level is None:
        raise ValueError(f"unknown log level: {name!r}")
    return level


def configure_logging(level_name: str) -> None:
    """Timestamped logs to stderr at the given level (HOMESERVER_LOG_LEVEL)."""
    level = parse_level(level_name)
    logging.basicConfig(level=level, format=LOG_FORMAT)
    logging.getLogger().setLevel(level)
