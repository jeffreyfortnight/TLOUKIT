"""Background jobs: work NEVER touches widgets.
Results are delivered to UI-thread slots via QueuedConnection.
For headless tests use job.wait() (joins thread, returns result dict).
"""
import threading
import uuid
from PySide6.QtCore import QObject, Signal

class JobCancelled(Exception):
    """Raised by a worker at a safe cancellation boundary."""


class JobSignals(QObject):
    progress = Signal(int, int, str)   # done, total, current name
    message = Signal(str, str)         # level, text
    finished = Signal(dict)            # result summary (always contains job_id)

class Job:
    def __init__(self, fn, *args, **kwargs):
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = JobSignals()  # created on caller's thread (UI thread in app)
        self.job_id = uuid.uuid4().hex[:8]
        self._cancel = threading.Event()
        self._thread = None
        self._result = None
        self._done = threading.Event()

    def cancel(self):
        self._cancel.set()

    def cancelled(self):
        return self._cancel.is_set()

    def start(self):
        def run():
            prog = lambda d, t, n: self.signals.progress.emit(d, t, n)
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

    def _log(self, level: str, text: str):
        try:
            self.signals.message.emit(level, text)
        except Exception:
            pass
