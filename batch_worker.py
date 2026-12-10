"""Cooperative QThread jobs. The shared runner bounds execution across windows."""

from threading import Event

from PySide6.QtCore import QThread, Signal


class BatchWorker(QThread):
    progress = Signal(int, int)
    result = Signal(object)
    error = Signal(str)

    def __init__(self, runner, session, requests, parent=None):
        super().__init__(parent)
        self.runner, self.session = runner, session
        self.requests = tuple(requests)
        self.cancelled = Event()

    def cancel(self):
        self.cancelled.set()

    def run(self):
        total = len(self.requests)
        for index, request in enumerate(self.requests, 1):
            if self.cancelled.is_set():
                break
            try:
                record = self.runner.run(self.session, request)
                self.result.emit(record)
            except Exception as exc:
                self.error.emit(str(exc))
            self.progress.emit(index, total)
