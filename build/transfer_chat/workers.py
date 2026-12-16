from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal


class FnWorker(QThread):
    """Run a callable off the UI thread; safe to destroy only after finished."""

    finished_ok = pyqtSignal(object)
    finished_err = pyqtSignal(str)

    def __init__(self, fn: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        # deleteLater must run after the OS thread has stopped (not from our
        # finished_ok/err slots, which can still race with run() returning).
        self.finished.connect(self.deleteLater)

    def run(self) -> None:
        try:
            self.finished_ok.emit(self._fn())
        except Exception as exc:  # noqa: BLE001
            self.finished_err.emit(str(exc))


def stop_workers(workers: list[QThread], timeout_ms: int = 8000) -> None:
    """Wait for (or force-stop) all workers before their parent is destroyed."""
    pending = list(workers)
    workers.clear()
    for worker in pending:
        try:
            worker.blockSignals(True)
            if worker.isRunning():
                if not worker.wait(timeout_ms):
                    worker.terminate()
                    worker.wait(1000)
            # finished→deleteLater may already be queued; also schedule if needed.
            if not worker.isRunning():
                worker.deleteLater()
        except RuntimeError:
            # C++ object already deleted.
            pass
