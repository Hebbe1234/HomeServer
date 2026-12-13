import asyncio
import logging
import time

import pytest

from homeserver.core.loop_watchdog import LoopWatchdog


def _busy_wait_marker(seconds: float) -> None:
    """Blocks the event loop; its name must show up in the logged stack."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        pass


async def test_logs_the_blocking_stack_when_the_loop_stalls(
    caplog: pytest.LogCaptureFixture,
) -> None:
    dog = LoopWatchdog(asyncio.get_running_loop(), threshold_seconds=0.2, poll_seconds=0.05)
    with caplog.at_level(logging.ERROR, logger="homeserver.core.loop_watchdog"):
        dog.start()
        try:
            await asyncio.sleep(0.1)  # let one heartbeat land
            _busy_wait_marker(0.7)
            await asyncio.sleep(0.2)
        finally:
            dog.stop()
    stalls = [r for r in caplog.records if "event loop stalled" in r.getMessage()]
    assert len(stalls) == 1  # one report per stall, not one per poll
    assert "_busy_wait_marker" in stalls[0].getMessage()


async def test_quiet_when_the_loop_stays_responsive(caplog: pytest.LogCaptureFixture) -> None:
    dog = LoopWatchdog(asyncio.get_running_loop(), threshold_seconds=0.3, poll_seconds=0.05)
    with caplog.at_level(logging.ERROR, logger="homeserver.core.loop_watchdog"):
        dog.start()
        try:
            for _ in range(10):
                await asyncio.sleep(0.05)
        finally:
            dog.stop()
    assert not [r for r in caplog.records if "event loop stalled" in r.getMessage()]


async def test_reports_again_after_the_loop_recovers(caplog: pytest.LogCaptureFixture) -> None:
    dog = LoopWatchdog(asyncio.get_running_loop(), threshold_seconds=0.2, poll_seconds=0.05)
    with caplog.at_level(logging.ERROR, logger="homeserver.core.loop_watchdog"):
        dog.start()
        try:
            await asyncio.sleep(0.1)
            _busy_wait_marker(0.5)
            await asyncio.sleep(0.3)  # recovered, heartbeats resume
            _busy_wait_marker(0.5)
            await asyncio.sleep(0.2)
        finally:
            dog.stop()
    assert len([r for r in caplog.records if "event loop stalled" in r.getMessage()]) == 2
