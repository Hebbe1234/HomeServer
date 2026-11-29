import logging
import re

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
    redact_access_logs()


_TOKEN_PARAM = re.compile(r"\btoken=[^&\s\"']*", re.IGNORECASE)
REDACTED = "token=REDACTED"


class RedactTokenFilter(logging.Filter):
    """Blank the value of any `token=` query parameter (feed URLs carry a secret there)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _TOKEN_PARAM.sub(REDACTED, record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                _TOKEN_PARAM.sub(REDACTED, a) if isinstance(a, str) else a for a in record.args
            )
        return True


def redact_access_logs() -> None:
    """Install the redaction on uvicorn's access log and on every root handler."""
    flt = RedactTokenFilter()
    for name in ("uvicorn.access", "uvicorn.error"):
        if not any(isinstance(f, RedactTokenFilter) for f in logging.getLogger(name).filters):
            logging.getLogger(name).addFilter(flt)
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, RedactTokenFilter) for f in handler.filters):
            handler.addFilter(flt)
