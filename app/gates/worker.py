
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Slot

from app.gates.runner import GateRunner, save_report
from app.sandbox.runner import SandboxRunner, SandboxPolicy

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

                if gate == "security_check":
                    result = runner.run_gate(self.project_root, gate)
                else:
                    command = runner._command_for(self.project_root, gate)
                    if command is None:
                        result = runner.run_gate(self.project_root, gate)
                    else:
                        self._active_sandbox = SandboxRunner(
                            SandboxPolicy(
                                timeout_s=self.timeout_s,
                                copy_project=True,
                                memory_limit_mb=768,
                                use_windows_job_object=True,
                            )
                        )
                        try:
                            sb = self._active_sandbox.run(command, self.project_root)
                            from app.gates.runner import GateResult
                            status = {
                                "PASS": "PASS",
                                "FAIL": "FAIL",
                                "TIMEOUT": "ERROR",
                                "CANCELLED": "ERROR",
                            }.get(sb.status, "ERROR")
                            output = (sb.stdout + ("\n" if sb.stdout and sb.stderr else "") + sb.stderr).strip()
                            output += (
                                f"\n\n[Sandbox] nível={sb.isolation_level}; "
                                f"rede_bloqueada={sb.network_enforced}; "
                                f"memoria_limitada={sb.memory_limit_enforced}; "
                                f"cancelado={sb.cancelled}"
                            )
                            result = GateResult(
                                gate, status, command, sb.returncode,
                                sb.duration_s, output[-30000:]
                            )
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
