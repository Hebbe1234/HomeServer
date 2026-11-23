import logging

import pytest

from homeserver.core.logging import configure_logging, parse_level


def test_parse_level_accepts_names_case_insensitively() -> None:
    assert parse_level("debug") == logging.DEBUG
    assert parse_level("WARNING") == logging.WARNING


def test_parse_level_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        parse_level("loud")


def test_configure_logging_sets_level_and_timestamped_format() -> None:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    root.handlers = []
    try:
        configure_logging("debug")
        assert root.level == logging.DEBUG
        [handler] = root.handlers
        assert handler.formatter is not None
        assert "%(asctime)s" in (handler.formatter._fmt or "")
    finally:
        root.handlers, root.level = saved_handlers, saved_level
