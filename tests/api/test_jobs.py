"""ReportJobs: one job per key, waiting with a timeout, errors surfaced."""

import threading

import pytest

from telescore.api.jobs import PENDING, ReportJobs


def test_same_key_runs_once_while_running() -> None:
    jobs = ReportJobs()
    gate = threading.Event()
    runs: list[int] = []

    def slow() -> str:
        runs.append(1)
        gate.wait(5)
        return "done"

    first = jobs.start("k", slow)
    second = jobs.start("k", slow)
    assert first is second
    assert jobs.wait("k", slow, timeout=0.01) is PENDING
    gate.set()
    assert first.result(timeout=5) == "done"
    assert runs == [1]


def test_finished_job_can_run_again() -> None:
    jobs = ReportJobs()
    assert jobs.wait("k", lambda: 1, timeout=5) == 1
    jobs.start("k", lambda: 2).result(timeout=5)
    assert jobs.wait("k", lambda: 3, timeout=5) == 3


def test_errors_are_raised_to_the_waiter() -> None:
    jobs = ReportJobs()

    def boom() -> None:
        raise RuntimeError("store down")

    with pytest.raises(RuntimeError, match="store down"):
        jobs.wait("k", boom, timeout=5)
