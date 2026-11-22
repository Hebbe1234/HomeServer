from homeserver.sources.base import MAX_ERROR_LENGTH, error_text


def test_short_message_is_kept() -> None:
    assert error_text(ValueError("boom")) == "boom"


def test_empty_message_falls_back_to_type_name() -> None:
    assert error_text(KeyError()) == "KeyError"


def test_long_message_is_capped() -> None:
    text = error_text(ValueError("x" * 5000))
    assert len(text) == MAX_ERROR_LENGTH
    assert text.endswith("…")


def test_message_at_the_limit_is_untouched() -> None:
    message = "y" * MAX_ERROR_LENGTH
    assert error_text(ValueError(message)) == message
