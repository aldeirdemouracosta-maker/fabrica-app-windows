
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Slot

from app.gates.runner import GateRunner, save_report

class GateWorker(QObject):
    finished = Signal(object, str)
    failed = Signal(str)
    progress = Signal(str)
    cancelled = Signal()

    def __init__(self, project_root: Path, stack: str, timeout_s: int = 90):
        super().__init__()
        self.project_root = Path(project_root)
        self.stack = stack
        self.timeout_s = timeout_s
        self._cancel = False
        self._active_sandbox = None

    @Slot()
    def run(self):
        try:
            runner = GateRunner(timeout_s=self.timeout_s)
            gates = runner.detect_gates(self.project_root, self.stack)
            results = []

            for gate in gates:
                if self._cancel:
                    self.cancelled.emit()
                    return

                self.progress.emit(gate)

                self._active_sandbox = runner.make_sandbox()
                try:
                    result = runner.run_gate(self.project_root, gate, sandbox=self._active_sandbox)
                finally:
                    self._active_sandbox = None

                results.append(result)

                if self._cancel:
                    self.cancelled.emit()
                    return

            report = save_report(self.project_root, results)
            self.finished.emit(results, str(report))
        except Exception as e:
            self.failed.emit(str(e))

    @Slot()
    def request_cancel(self):
        self._cancel = True
        if self._active_sandbox is not None:
            self._active_sandbox.cancel()
