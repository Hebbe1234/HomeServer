from datetime import timedelta

import pytest

from homeserver.core import tokens
from tests.helpers import T0


def test_generated_token_round_trips_and_only_the_hash_is_stored() -> None:
    new = tokens.generate()
    parsed = tokens.parse(new.token)
    assert parsed is not None
    token_id, secret = parsed
    assert token_id == new.token_id
    assert secret not in new.secret_hash
    assert tokens.matches(secret, new.secret_hash)
    assert not tokens.matches(secret + "x", new.secret_hash)
    assert "hs_" in new.token and new.token not in repr(new)


@pytest.mark.parametrize("bad", ["", "abc", "hs_", "hs_abc", "hs__secret", "hs_id_", "Bearer x"])
def test_parse_rejects_anything_not_shaped_like_ours(bad: str) -> None:
    assert tokens.parse(bad) is None


def test_two_tokens_differ() -> None:
    assert tokens.generate().token != tokens.generate().token


def test_expiry_defaults_to_90_days_and_is_capped_at_a_year() -> None:
    assert tokens.expiry(T0, None) == T0 + timedelta(days=90)
    assert tokens.expiry(T0, timedelta(days=365)) == T0 + timedelta(days=365)
    with pytest.raises(ValueError):
        tokens.expiry(T0, timedelta(days=366))
    with pytest.raises(ValueError):
        tokens.expiry(T0, timedelta(0))
