"""Background jobs: work NEVER touches widgets.
Results are delivered to UI-thread slots via QueuedConnection.
For headless tests use job.wait() (joins the thread, returns result dict).

2026-11-05 (review): a watchdog watches every live job's heartbeat. Python
cannot kill a stuck thread, so a hung worker is honestly *reported* instead of
silently freezing the pipeline: progress and log signals double as the
heartbeat; first a "no progress" warning, then an escalation that names the
real way out (Cancel at the next safe checkpoint, or closing the app —
closeEvent drains with a hard deadline). Intervals are module constants so
tests can shrink them.
"""
import threading
import time
import uuid
import weakref
from PySide6.QtCore import QObject, Signal

class JobCancelled(Exception):
    """Raised by a worker at a safe cancellation boundary."""

STALL_WARN_AFTER = 60.0        # no heartbeat this long -> first warning
STALL_ESCALATE_AFTER = 300.0   # no heartbeat this long -> escalation
WATCHDOG_INTERVAL = 15.0       # watchdog scan period

class JobSignals(QObject):
    progress = Signal(int, int, str)   # done, total, current name
    message = Signal(str, str)         # level, text
    finished = Signal(dict)            # result summary (always contains job_id)

_live = weakref.WeakValueDictionary()   # job_id -> Job; finished/dropped jobs vanish
_lock = threading.Lock()
_watchdog_thread = None


def _ensure_watchdog():
    global _watchdog_thread
    with _lock:
        if _watchdog_thread is None or not _watchdog_thread.is_alive():
            _watchdog_thread = threading.Thread(
                target=_watchdog_loop, daemon=True, name="tloukit-watchdog")
            _watchdog_thread.start()


def _watchdog_loop():
    # constants are re-read on every tick and the scan fires whenever the
    # time since the last scan exceeds the CURRENT interval — a fixed
    # `next_scan` captured at thread start ignored later tuning (and made
    # the watchdog silent for up to 15 s in the test suite)
    last_scan = time.monotonic()
    while True:
        now = time.monotonic()
        interval = WATCHDOG_INTERVAL if WATCHDOG_INTERVAL > 0 else 0.05
        if now - last_scan >= interval:
            last_scan = now
            _scan_once(now)
        time.sleep(min(0.05, max(0.002, interval / 4)))


def _scan_once(now):
    # the watchdog must survive anything: a dead watchdog means silent
    # hangs again (a WeakValueDictionary can raise KeyError mid-iteration
    # when a job's last reference dies during the scan)
    try:
        items = list(_live.items())
    except Exception:
        return
    for _job_id, job in items:
        try:
            if job._result is not None:
                continue
            stall = now - job._heartbeat
            if stall >= STALL_ESCALATE_AFTER and not job._stall_escalated:
                job._stall_escalated = True
                job.signals.message.emit(
                    "WARNING",
                    f"{job.label}: no progress for {int(stall)} s — likely hung. "
                    "Cancel takes effect at the next safe checkpoint; closing the "
                    "app is the only force-exit for a truly stuck step.")
            elif stall >= STALL_WARN_AFTER and not job._stall_warned:
                job._stall_warned = True
                job.signals.message.emit(
                    "WARNING",
                    f"{job.label}: no progress for {int(stall)} s — a long step or a hang.")
        except Exception:
            continue


class Job:
    def __init__(self, fn, *args, label="", **kwargs):
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.label = label or getattr(fn, "__name__", "")
        if self.label in ("", "<lambda>"):   # lambdas carry a placeholder name
            self.label = "job"
        self.signals = JobSignals()  # created on caller's thread (UI thread in app)
        self.job_id = uuid.uuid4().hex[:8]
        self._cancel = threading.Event()
        self._thread = None
        self._result = None
        self._done = threading.Event()
        self._heartbeat = time.monotonic()
        self._stall_warned = False
        self._stall_escalated = False

    def cancel(self):
        self._cancel.set()

    def cancelled(self):
        return self._cancel.is_set()

    def start(self):
        _live[self.job_id] = self
        _ensure_watchdog()

        def run():
            def prog(d, t, n):
                self._touch()
                self.signals.progress.emit(d, t, n)
            self._touch()
            try:
                res = self.fn(*self.args, progress=prog,
                              cancel=self.cancelled, log=self._log, **self.kwargs)
                res = dict(res or {})
            except JobCancelled as ex:
                res = {"ok": 0, "skipped": 0, "errors": [],
                       "cancelled": True, "cancel_reason": str(ex),
                       "bytes": 0, "files": 0}
            except Exception as ex:
                import traceback
                res = {"ok": 0, "skipped": 0,
                       "errors": [f"FATAL {type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}"],
                       "bytes": 0, "files": 0}
            res["job_id"] = self.job_id
            res["cancelled"] = bool(res.get("cancelled") or self.cancelled())
            self._result = res
            self._done.set()
            try:
                self.signals.finished.emit(res)
            except Exception:
                pass
        self._thread = threading.Thread(target=run, daemon=True, name=f"tloukit-{self.job_id}")
        self._thread.start()
        return self.job_id

    def wait(self, timeout=None):
        self._done.wait(timeout)
        if self._thread is not None:
            self._thread.join(timeout)
        return self._result

    def _touch(self):
        self._heartbeat = time.monotonic()

    def _log(self, level: str, text: str):
        self._touch()
        try:
            self.signals.message.emit(level, text)
        except Exception:
            pass
