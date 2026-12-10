"""Gates (compilação/testes) e ZIP portátil.

Mixin de ``MainWindow``: usa os atributos criados em ``MainWindow.__init__``.
"""
from pathlib import Path
from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QFileDialog, QMessageBox,
)

from app.gates.worker import GateWorker
from app.gates.runner import summarize_results, conclusion_score
from app.builders.release import ReleaseBuilder
from app.gates.problem_parser import parse_problems



class GateActionsMixin:
    def run_gates(self):
        if not self.current_project:
            QMessageBox.information(self, "Gates", "Abra ou importe um projeto primeiro.")
            return
        if self.gate_thread is not None:
            QMessageBox.information(self, "Gates", "Já existe uma execução em andamento.")
            return

        self.run_gates_btn.setEnabled(False)
        self.cancel_gates_btn.setEnabled(True)
        self.gate_summary.setText("Executando...")
        self.gate_list.setText("Preparando gates...")
        self.log("[GATES] Execução iniciada.")

        self.gate_thread = QThread(self)
        self.gate_worker = GateWorker(self.current_project, self.current_stack, timeout_s=90)
        self.gate_worker.moveToThread(self.gate_thread)

        self.gate_thread.started.connect(self.gate_worker.run)
        self.gate_worker.progress.connect(self._gate_progress)
        self.gate_worker.finished.connect(self._gates_finished)
        self.gate_worker.failed.connect(self._gates_failed)
        self.gate_worker.cancelled.connect(self._gates_cancelled)

        self.gate_worker.finished.connect(self.gate_thread.quit)
        self.gate_worker.failed.connect(self.gate_thread.quit)
        self.gate_worker.cancelled.connect(self.gate_thread.quit)
        self.gate_thread.finished.connect(self._gates_cleanup)
        self.gate_thread.start()

    def _gate_progress(self, gate_name):
        self.log(f"[GATES] Executando: {gate_name}")
        self.gate_list.setText(f"Executando: {gate_name}")

    def _gates_finished(self, results, report_path):
        summary = summarize_results(results)
        self.gate_summary.setText(
            f"{summary.get('PASS',0)} PASS / {summary.get('total',0)}"
        )

        lines = []
        for r in results:
            icon = "✓" if r.status == "PASS" else ("–" if r.status == "SKIP" else "✖")
            lines.append(f"{icon} {r.name}: {r.status}")

            self.log(f"[GATE:{r.status}] {r.name} ({r.duration_s}s)")
            if r.output:
                self.log(r.output[-2000:])

        self.gate_list.setText("\n".join(lines))

        score = conclusion_score(results)
        if score is None:
            self.score.setValue(0)
            self.score.setFormat("— / 100")
            self.score_details.setText("Nenhum gate aplicável foi executado.")
        else:
            self.score.setValue(score)
            self.score.setFormat(f"{score} / 100")
            self.score_details.setText(
                f"{summary.get('PASS', 0)} de {summary['total'] - summary.get('SKIP', 0)} "
                "gates executados passaram (SKIP não conta)."
            )
        self.log(f"[GATES] Relatório salvo em: {report_path}")

        problems = []
        for r in results:
            if r.status in ("FAIL", "ERROR") and r.output:
                problems.extend(parse_problems(r.output, r.name, self.current_project))
        self.problems_widget.set_problems(problems)
        self.gates_log.setPlainText("\n".join(f"{r.name}: {r.status}\n{r.output}\n" for r in results))

        details = []
        for r in results:
            cmd = " ".join(r.command) if r.command else "(checagem interna)"
            details.append(
                f"## {r.name}\nSTATUS: {r.status}\nCOMANDO: {cmd}\n"
                f"TEMPO: {r.duration_s}s\n\n{r.output}\n"
            )
        self.build_view.setPlainText("\n\n".join(details))

    def _gates_failed(self, message):
        self.gate_summary.setText("ERRO")
        self.gate_list.setText(message)
        self.log(f"[GATES:ERRO] {message}")

    def cancel_gates(self):
        if self.gate_worker is None:
            return
        self.log("[GATES] Cancelamento solicitado pelo usuário.")
        self.gate_list.setText("Cancelando execução...")
        self.gate_worker.request_cancel()

    def _gates_cancelled(self):
        self.gate_summary.setText("CANCELADO")
        self.gate_list.setText("Execução cancelada pelo usuário.")
        self.log("[GATES] Execução cancelada.")

    def _gates_cleanup(self):
        self.run_gates_btn.setEnabled(True)
        self.cancel_gates_btn.setEnabled(False)
        if self.gate_worker is not None:
            self.gate_worker.deleteLater()
        if self.gate_thread is not None:
            self.gate_thread.deleteLater()
        self.gate_worker = None
        self.gate_thread = None

    def build_portable_release(self):
        if not self.current_project:
            QMessageBox.information(self, "Release", "Abra ou importe um projeto primeiro.")
            return

        folder = QFileDialog.getExistingDirectory(self, "Escolher pasta para release")
        if not folder:
            return

        try:
            artifact = ReleaseBuilder(self.current_project).build_portable_zip(Path(folder))
            self.log(f"[BUILD] ZIP portátil: {artifact.path}")
            self.log(f"[BUILD] SHA-256: {artifact.sha256}")
            self.build_view.setPlainText(
                f"RELEASE PORTÁTIL GERADO\n\n"
                f"Arquivo: {artifact.path}\n"
                f"Tamanho: {artifact.size} bytes\n"
                f"SHA-256: {artifact.sha256}\n"
            )
            QMessageBox.information(self, "Release concluído", f"ZIP criado:\n{artifact.path}")
        except Exception as e:
            self.log(f"[BUILD:ERRO] {e}")
            QMessageBox.critical(self, "Falha no release", str(e))
