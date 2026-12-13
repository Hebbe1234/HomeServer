from homeserver.tap import hash_token, new_token, token_matches


def test_token_is_long_random_and_matches_only_itself() -> None:
    a, b = new_token(), new_token()
    assert a != b and len(a) >= 40
    assert token_matches(a, hash_token(a))
    assert not token_matches(b, hash_token(a))
    assert not token_matches("", hash_token(a))


def test_stored_value_is_a_hash_not_the_token() -> None:
    t = new_token()
    assert t not in hash_token(t) and len(hash_token(t)) == 64
