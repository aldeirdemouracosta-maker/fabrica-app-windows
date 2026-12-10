
from __future__ import annotations

import threading
from PySide6.QtCore import QObject, Signal, Slot

from app.ai.inference_benchmark import InferenceBenchmark


class BenchmarkWorker(QObject):
    progress = Signal(int, int, str)
    result_ready = Signal(object)
    finished = Signal()
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, profile, models, timeout_s=120, headers=None):
        """``models``: nomes de modelo (str); cada um é medido uma vez."""
        super().__init__()
        self.profile = profile
        self.models = list(models)
        self.headers = headers or {}
        self.timeout_s = timeout_s
        self.cancel_event = threading.Event()

    @Slot()
    def run(self):
        try:
            total = len(self.models)
            for i, model in enumerate(self.models, start=1):
                if self.cancel_event.is_set():
                    self.cancelled.emit()
                    return

                self.progress.emit(i - 1, total, model)
                result = InferenceBenchmark(self.timeout_s).run(
                    self.profile,
                    model,
                    headers=self.headers,
                    cancel_event=self.cancel_event,
                )
                self.result_ready.emit(result)

                if result.cancelled or self.cancel_event.is_set():
                    self.cancelled.emit()
                    return

                self.progress.emit(i, total, model)

            self.finished.emit()
        except Exception as e:
            self.failed.emit(str(e))

    @Slot()
    def request_cancel(self):
        self.cancel_event.set()
