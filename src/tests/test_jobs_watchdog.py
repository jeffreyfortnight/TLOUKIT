"""2026-11-05 (review): the Job watchdog reports stalls instead of hanging
silently. Python cannot kill a stuck thread — the honest contract is a
heartbeat warning, then an escalation that names the way out.

Note: PySide keeps weak references to plain-callable signal connections, so
every slot here is held in a variable for the lifetime of the job.
"""
import time

import pytest

import jobs


@pytest.fixture()
def fast_watchdog(monkeypatch):
    monkeypatch.setattr(jobs, "STALL_WARN_AFTER", 0.05)
    monkeypatch.setattr(jobs, "STALL_ESCALATE_AFTER", 10.0)
    monkeypatch.setattr(jobs, "WATCHDOG_INTERVAL", 0.05)


def _collect(job, got):
    # hold the reference, or PySide may garbage-collect the bare callable
    slot = lambda lvl, txt: got.append((lvl, txt))  # noqa: E731
    job.signals.message.connect(slot)
    return slot


def test_stalled_job_gets_a_warning(qtbot, fast_watchdog):
    job = jobs.Job(lambda progress=None, cancel=None, log=None: time.sleep(0.4),
                   label="stalled test")
    got = []
    _collect(job, got)
    with qtbot.waitSignal(job.signals.finished, timeout=5000):
        job.start()
    assert any("no progress" in txt for _lvl, txt in got), (
        got,
        "watchdog alive: %s" % (jobs._watchdog_thread.is_alive()
                                if jobs._watchdog_thread else None),
        "live jobs: %s" % [(v.label, round(time.monotonic() - v._heartbeat, 2))
                           for _k, v in list(jobs._live.items())],
        "warn after: %s interval: %s" % (jobs.STALL_WARN_AFTER, jobs.WATCHDOG_INTERVAL))


def test_healthy_job_never_warns(qtbot, fast_watchdog):
    job = jobs.Job(lambda progress=None, cancel=None, log=None: time.sleep(0.01),
                   label="healthy test")
    got = []
    _collect(job, got)
    with qtbot.waitSignal(job.signals.finished, timeout=5000):
        job.start()
    time.sleep(0.3)
    assert not any("no progress" in txt for _lvl, txt in got), got


def test_progress_keeps_the_heartbeat_alive(qtbot, fast_watchdog):
    """A worker that reports progress every few ms must never trip the
    watchdog even though it runs longer than STALL_WARN_AFTER."""

    def worker(progress=None, cancel=None, log=None):
        for i in range(12):
            time.sleep(0.03)
            progress(i, 12, "step")

    job = jobs.Job(worker, label="heartbeating test")
    got = []
    _collect(job, got)
    with qtbot.waitSignal(job.signals.finished, timeout=5000):
        job.start()
    assert not any("no progress" in txt for _lvl, txt in got), got


def test_label_falls_back_to_the_function_name():
    def some_worker(progress=None, cancel=None, log=None):
        return {}
    job = jobs.Job(some_worker)
    assert job.label == "some_worker"
    assert jobs.Job(lambda **kw: {}).label == "job"  # lambda has no real name
