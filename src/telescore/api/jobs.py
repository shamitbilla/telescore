"""Background report jobs, deduplicated by key.

Submitting an attempt starts its report in a worker thread, so the phone gets its answer at
once. The report endpoint then waits a little for the same job (never starts a second one).

Why waiting matters on Cloud Run: CPU is only guaranteed while a request is open. A job left
running after the submit response could be throttled; the student's polling request keeps the
instance busy until the report is ready. If a different instance gets the poll, it starts the
job itself; reports have fixed ids, so a duplicate run just overwrites the same document.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import TypeVar

logger = logging.getLogger(__name__)

R = TypeVar("R")

PENDING = object()  # returned by wait() when the job is still running


class ReportJobs:
    """A small thread pool that runs at most one job per key at a time."""

    def __init__(self, max_workers: int = 4) -> None:
        """Start an empty pool."""
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="report")
        self._running: dict[str, Future] = {}
        self._lock = threading.RLock()  # re-entrant: a job that is already done calls back inside start()

    def start(self, key: str, fn: Callable[[], R]) -> "Future[R]":
        """Run fn in the background unless a job with this key is already running; return its future."""
        with self._lock:
            future = self._running.get(key)
            if future is None or future.done():  # done but not yet forgotten counts as finished
                future = self._pool.submit(fn)
                self._running[key] = future
                future.add_done_callback(lambda f, k=key: self._finished(k, f))
            return future

    def wait(self, key: str, fn: Callable[[], R], timeout: float) -> "R | object":
        """Start (or join) the job and wait up to `timeout` seconds. Returns its result or PENDING.

        Exceptions raised by the job are re-raised here.
        """
        future = self.start(key, fn)
        try:
            return future.result(timeout=timeout)
        except FutureTimeout:
            return PENDING

    def _finished(self, key: str, future: Future) -> None:
        """Forget a finished job, logging any failure."""
        with self._lock:
            if self._running.get(key) is future:
                del self._running[key]
        if not future.cancelled() and future.exception() is not None:
            logger.error("report job %s failed: %s", key, future.exception())

    def shutdown(self) -> None:
        """Stop accepting jobs and wait for running ones."""
        self._pool.shutdown(wait=True)
