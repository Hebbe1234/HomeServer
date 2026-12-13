"""Log what the event loop thread is doing when it stops responding.

The app runs one asyncio loop for requests and scheduled jobs. A job that blocks or spins
freezes everything (health check, Hub, scheduler) with nothing in the logs. A daemon thread
asks the loop for a heartbeat every `poll_seconds`; when none has landed for `threshold_seconds`
it logs the loop thread's stack once, so the offending code is named in `docker logs`.
"""

import asyncio
import logging
import sys
import threading
import time
import traceback

logger = logging.getLogger(__name__)


class LoopWatchdog:
    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        threshold_seconds: float = 10.0,
        poll_seconds: float = 1.0,
    ) -> None:
        self._loop = loop
        self._threshold = threshold_seconds
        self._poll = poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop_thread_id: int | None = None
        self._last_beat = time.monotonic()
        self._reported = False

    def start(self) -> None:
        # Called from the loop thread (the lifespan), so this is the thread to inspect.
        self._loop_thread_id = threading.get_ident()
        self._last_beat = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="loop-watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self._poll * 2 + 1)

    def _beat(self) -> None:
        self._last_beat = time.monotonic()
        self._reported = False

    def _run(self) -> None:
        while not self._stop.wait(self._poll):
            try:
                self._loop.call_soon_threadsafe(self._beat)
            except RuntimeError:  # loop closed
                return
            stalled_for = time.monotonic() - self._last_beat
            if stalled_for >= self._threshold and not self._reported:
                self._reported = True
                self._report(stalled_for)

    def _report(self, stalled_for: float) -> None:
        frame = sys._current_frames().get(self._loop_thread_id or 0)
        stack = "".join(traceback.format_stack(frame)) if frame is not None else "<no frame>"
        logger.error("event loop stalled for %.1fs; loop thread stack:\n%s", stalled_for, stack)
