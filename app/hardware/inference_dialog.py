"""Benchmark de inferência do servidor de IA em uso (llama.cpp, Ollama ou outro).

Mede o perfil usado pela tarefa "code" (a do agente): tokens/s de geração,
tempo de processamento do prompt e duração total. Guarda o histórico e
avisa quando a velocidade cai em relação às medições anteriores.
"""
from __future__ import annotations

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QPlainTextEdit,
    QLabel, QSpinBox, QProgressBar, QSplitter,
)

from app.ai.inference_benchmark import BenchmarkCache
from app.hardware.benchmark_worker import BenchmarkWorker
from app.hardware.history_chart import BenchmarkHistoryChart
from app.hardware.regression import detect_regression


class InferenceBenchmarkDialog(QDialog):
    def __init__(self, router, routing_manager, cache_path, parent=None):
        super().__init__(parent)
        self.router = router
        self.cache = BenchmarkCache(cache_path)
        self.thread = None
        self.worker = None
        self.setWindowTitle("Benchmark de IA")
        self.resize(860, 560)

        outer = QVBoxLayout(self)
        self.target_lbl = QLabel()
        self.target_lbl.setWordWrap(True)
        outer.addWidget(self.target_lbl)

        row = QHBoxLayout()
        row.addWidget(QLabel("Rodadas:"))
        self.rounds = QSpinBox()
        self.rounds.setRange(1, 10)
        self.rounds.setValue(3)
        row.addWidget(self.rounds)
        self.run_btn = QPushButton("Medir")
        self.run_btn.clicked.connect(self.run_benchmark)
        row.addWidget(self.run_btn)
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_benchmark)
        row.addWidget(self.cancel_btn)
        row.addStretch()
        outer.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        outer.addWidget(self.progress)

        split = QSplitter()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        split.addWidget(self.output)
        self.chart = BenchmarkHistoryChart()
        split.addWidget(self.chart)
        split.setSizes([520, 320])
        outer.addWidget(split, 1)

        self._resolve_target()
        self.refresh_history()

    def _resolve_target(self):
        self.profile, model = self.router.resolved_target("code")
        try:
            self.model = self.router._resolve_model(self.profile, model)
        except Exception:
            self.model = model
        ctx = self.router.server_context_tokens(self.profile)
        self.target_lbl.setText(
            f"Servidor medido (tarefa de código/agente): {self.profile.name}\n"
            f"{self.profile.base_url} • modelo: {self.model}"
            + (f" • contexto: {ctx} tokens" if ctx else "")
        )

    def refresh_history(self):
        history = self.cache.history_for_model(self.profile.provider, self.model)
        self.chart.set_history(history[-30:])
        lines = [f"Histórico: {len(history)} medição(ões) válidas deste modelo."]
        if history:
            last = history[-1]
            lines.append(self._describe(last, "Última"))
        reg = detect_regression(history)
        lines.append(f"Tendência: {reg.status} — {reg.message}")
        self.output.setPlainText("\n".join(lines))

    @staticmethod
    def _describe(r, label):
        parts = [f"{label}: {r.tokens_per_second or '?'} tokens/s"]
        if r.ttft_s is not None:
            parts.append(f"prompt {r.ttft_s:.2f}s")
        if r.total_s is not None:
            parts.append(f"total {r.total_s:.2f}s")
        if r.eval_count:
            parts.append(f"{r.eval_count} tokens gerados")
        return " • ".join(parts)

    def run_benchmark(self):
        if self.thread is not None:
            return
        self._resolve_target()
        try:
            headers = self.router._headers_for(self.profile)
        except Exception as e:
            self.output.appendPlainText(f"ERRO: {e}")
            return
        n = self.rounds.value()
        self.output.appendPlainText(f"\nMedindo {n} rodada(s)…")
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setValue(0)

        self.thread = QThread(self)
        self.worker = BenchmarkWorker(self.profile, [self.model] * n, headers=headers)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._on_progress)
        self.worker.result_ready.connect(self._on_result)
        self.worker.failed.connect(lambda m: self.output.appendPlainText(f"ERRO: {m}"))
        for sig in (self.worker.finished, self.worker.failed, self.worker.cancelled):
            sig.connect(self.thread.quit)
        self.thread.finished.connect(self._cleanup)
        self.thread.start()

    def cancel_benchmark(self):
        if self.worker is not None:
            self.worker.request_cancel()

    def _on_progress(self, current, total, _model):
        self.progress.setValue(int(100 * current / max(1, total)))

    def _on_result(self, result):
        if result.success:
            self.cache.append(result)
            self.output.appendPlainText(self._describe(result, "Rodada"))
        else:
            self.output.appendPlainText(f"Falhou: {result.error}")

    def _cleanup(self):
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        if self.worker is not None:
            self.worker.deleteLater()
        if self.thread is not None:
            self.thread.deleteLater()
        self.worker = None
        self.thread = None
        text = self.output.toPlainText()
        self.refresh_history()
        self.output.setPlainText(text + "\n\n" + self.output.toPlainText())

    def closeEvent(self, event):
        self.cancel_benchmark()
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait(3000)
        event.accept()
