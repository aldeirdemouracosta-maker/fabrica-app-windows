"""Executa funções demoradas numa QThread e devolve o resultado na thread da interface."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QThread, Signal, Slot


class _Job(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, fn: Callable, with_progress: bool):
        super().__init__()
        self.fn = fn
        self.with_progress = with_progress

    def run(self):
        try:
            result = self.fn(self.progress.emit) if self.with_progress else self.fn()
        except Exception as e:  # mostrado ao usuário pela interface
            self.failed.emit(str(e))
        else:
            self.done.emit(result)


class _Relay(QObject):
    """Vive na thread da interface: garante que os callbacks rodem nela (e não na thread do trabalho)."""

    def __init__(self, on_done, on_error, on_progress, parent):
        super().__init__(parent)
        self.cbs = (on_done, on_error, on_progress)

    @Slot(object)
    def done(self, value):
        if self.cbs[0]:
            self.cbs[0](value)

    @Slot(str)
    def failed(self, msg):
        if self.cbs[1]:
            self.cbs[1](msg)

    @Slot(object)
    def progress(self, value):
        if self.cbs[2]:
            self.cbs[2](value)

    @Slot()
    def finish(self):
        self.cleanup()


class Background:
    """Guarda as threads vivas até terminarem (senão o Qt as destrói no meio)."""

    def __init__(self, parent: QObject):
        self.parent = parent
        self.running: list[tuple[QThread, _Job]] = []

    def start(self, fn: Callable, on_done: Callable | None = None, on_error: Callable | None = None,
              on_progress: Callable | None = None) -> _Job:
        thread = QThread(self.parent)
        job = _Job(fn, on_progress is not None)
        job.moveToThread(thread)
        relay = _Relay(on_done, on_error, on_progress, self.parent)
        thread.started.connect(job.run)
        job.done.connect(relay.done)
        job.failed.connect(relay.failed)
        job.progress.connect(relay.progress)
        job.done.connect(thread.quit)
        job.failed.connect(thread.quit)
        pair = (thread, job)
        self.running.append(pair)

        def cleanup():
            if pair in self.running:
                self.running.remove(pair)
            job.deleteLater()
            thread.deleteLater()
            relay.deleteLater()

        relay.cleanup = cleanup
        thread.finished.connect(relay.finish)
        thread.start()
        return job

    def wait_all(self, ms: int = 5000):
        for thread, _ in list(self.running):
            thread.quit()
            thread.wait(ms)
