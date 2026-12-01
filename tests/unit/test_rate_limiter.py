from datetime import timedelta

from homeserver.core.ratelimit import RateLimiter
from tests.helpers import T0


def test_allows_up_to_the_limit_then_blocks_until_the_window_passes() -> None:
    limiter = RateLimiter(max_hits=2, window=timedelta(minutes=1))
    assert limiter.allow("a", T0)
    assert limiter.allow("a", T0 + timedelta(seconds=1))
    assert not limiter.allow("a", T0 + timedelta(seconds=2))
    assert limiter.allow("b", T0 + timedelta(seconds=2))  # keys are independent
    assert limiter.allow("a", T0 + timedelta(seconds=62))


def test_blocked_attempts_do_not_extend_the_block() -> None:
    limiter = RateLimiter(max_hits=1, window=timedelta(minutes=1))
    assert limiter.allow("a", T0)
    for s in range(1, 50):
        assert not limiter.allow("a", T0 + timedelta(seconds=s))
    assert limiter.allow("a", T0 + timedelta(seconds=61))
