
from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QPlainTextEdit,
    QLabel, QComboBox, QMessageBox, QProgressBar, QFileDialog, QSplitter
)

from app.ai.inference_benchmark import BenchmarkCache
from app.ai.inventory import ModelInventory
from app.hardware.model_advisor import ModelAdvisor, ModelCandidate
from app.hardware.performance_modes import MODES, choose_model
from app.hardware.regression import detect_regression
from app.hardware.benchmark_worker import BenchmarkWorker
from app.hardware.history_chart import BenchmarkHistoryChart
from app.system.diagnostics import SystemDiagnostics
from app.ai.task_router import TaskRoute
from app.reports.hardware_ai_report import HardwareAIReportExporter


class InferenceBenchmarkDialog(QDialog):
    def __init__(self, router, routing_manager, cache_path, parent=None):
        super().__init__(parent)
        self.router = router
        self.rm = routing_manager
        self.cache = BenchmarkCache(cache_path)
        self.inventory = ModelInventory(router)
        self.results = {}
        self.assessments = []

        self.thread = None
        self.worker = None

        self.setWindowTitle("Benchmark Real de IA — Pro")
        self.resize(980, 720)

        outer = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Modo:"))
        self.mode = QComboBox()
        for mid, m in MODES.items():
            self.mode.addItem(f"{m.label} — {m.description}", mid)
        top.addWidget(self.mode, 1)

        self.run_one_btn = QPushButton("Benchmark modelo")
        self.run_one_btn.clicked.connect(self.run_selected)
        self.run_all_btn = QPushButton("Benchmark todos")
        self.run_all_btn.clicked.connect(self.run_all)
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_benchmark)
        apply_btn = QPushButton("Aplicar modo")
        apply_btn.clicked.connect(self.apply_mode)
        export_btn = QPushButton("Exportar relatório")
        export_btn.clicked.connect(self.export_report)

        top.addWidget(self.run_one_btn)
        top.addWidget(self.run_all_btn)
        top.addWidget(self.cancel_btn)
        top.addWidget(apply_btn)
        top.addWidget(export_btn)
        outer.addLayout(top)

        row = QHBoxLayout()
        row.addWidget(QLabel("Modelo:"))
        self.models = QComboBox()
        self.models.currentIndexChanged.connect(self.refresh_chart)
        row.addWidget(self.models, 1)
        outer.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        outer.addWidget(self.progress)

        split = QSplitter()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        split.addWidget(self.output)

        self.chart = BenchmarkHistoryChart()
        split.addWidget(self.chart)
        split.setSizes([620, 320])
        outer.addWidget(split, 1)

        self.reload_models()

    def _vram(self, report):
        vals = []
        for g in report.gpus:
            mb = g.get("memory_mb")
            if mb:
                vals.append(float(mb) / 1024.0)
        return max(vals) if vals else None

    def reload_models(self):
        self.models.clear()
        items = self.inventory.ollama_models()
        for x in items:
            self.models.addItem(x.name, x)

        report = SystemDiagnostics().collect()
        advisor = ModelAdvisor(report.ram_gb, self._vram(report))
        self.assessments = [
            advisor.assess(ModelCandidate(x.name, x.size_bytes, x.provider))
            for x in items
        ]
        self.refresh_output()
        self.refresh_chart()

    def refresh_output(self):
        lines = ["=== MODELOS / RESULTADOS ==="]
        for a in self.assessments:
            b = self.results.get(a.name) or self.cache.latest_for_model("ollama", a.name)
            line = f"- {a.name}: {a.fit}"
            if b and b.success:
                if b.ttft_s is not None:
                    line += f" • TTFT {b.ttft_s:.3f}s"
                if b.tokens_per_second is not None:
                    line += f" • {b.tokens_per_second:.2f} tok/s"
                if b.total_s is not None:
                    line += f" • total {b.total_s:.3f}s"

                history = self.cache.history_for_model("ollama", a.name)
                reg = detect_regression(history)
                if reg.status in {"WARNING", "REGRESSION"}:
                    line += f" • {reg.status}: {reg.delta_percent:+.1f}%"
            lines.append(line)
        self.output.setPlainText("\n".join(lines))

    def refresh_chart(self):
        item = self.models.currentData()
        if not item:
            self.chart.set_history([])
            return
        history = self.cache.history_for_model("ollama", item.name)
        self.chart.set_history(history)

    def _ollama_profile(self):
        for p in self.router.profile_manager.list_profiles():
            if p.provider == "ollama":
                return p
        return None

    def run_selected(self):
        item = self.models.currentData()
        if not item:
            QMessageBox.information(self, "Benchmark", "Nenhum modelo Ollama selecionado. Instale um modelo e verifique a conexão local.")
            return
        self._start_worker([item])

    def run_all(self):
        items = [self.models.itemData(i) for i in range(self.models.count())]
        items = [x for x in items if x is not None]
        if not items:
            QMessageBox.information(self, "Benchmark", "Nenhum modelo Ollama encontrado.")
            return
        self._start_worker(items)

    def _start_worker(self, items):
        if self.thread is not None:
            return
        profile = self._ollama_profile()
        if profile is None:
            QMessageBox.warning(self, "Benchmark", "Perfil Ollama não encontrado.")
            return

        self.thread = QThread(self)
        self.worker = BenchmarkWorker(profile, items, timeout_s=120)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._on_progress)
        self.worker.result_ready.connect(self._on_result)
        self.worker.finished.connect(self._on_finished)
        self.worker.cancelled.connect(self._on_cancelled)
        self.worker.failed.connect(self._on_failed)

        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.cancelled.connect(self.worker.deleteLater)
        self.worker.failed.connect(self.worker.deleteLater)
        self.worker.finished.connect(self.thread.quit)
        self.worker.cancelled.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.finished.connect(self._cleanup_worker)

        self.run_one_btn.setEnabled(False)
        self.run_all_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setValue(0)
        self.thread.start()

    def cancel_benchmark(self):
        if self.worker:
            self.worker.request_cancel()
            self.output.appendPlainText("\nCancelamento solicitado...")

    def _on_progress(self, current, total, model):
        pct = int((current / max(1, total)) * 100)
        self.progress.setValue(pct)
        self.output.appendPlainText(f"\nExecutando: {model}")

    def _on_result(self, result):
        self.results[result.model] = result
        self.cache.append(result)

        if result.success:
            self.output.appendPlainText(
                f"OK {result.model}: TTFT={result.ttft_s}s | "
                f"TPS={result.tokens_per_second} | total={result.total_s}s"
            )
        elif result.cancelled:
            self.output.appendPlainText(f"CANCELADO {result.model}")
        else:
            self.output.appendPlainText(f"FALHA {result.model}: {result.error}")

        self.refresh_output()
        self.refresh_chart()

    def _on_finished(self):
        self.progress.setValue(100)
        self.output.appendPlainText("\nBenchmark concluído.")

    def _on_cancelled(self):
        self.output.appendPlainText("\nBenchmark cancelado pelo usuário.")

    def _on_failed(self, message):
        self.output.appendPlainText(f"\nErro no worker: {message}")

    def _cleanup_worker(self):
        if self.thread:
            self.thread.deleteLater()
        self.worker = None
        self.thread = None
        self.run_one_btn.setEnabled(True)
        self.run_all_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def apply_mode(self):
        if not self.assessments:
            QMessageBox.information(self, "Modo", "Nenhum modelo disponível para aplicar este modo.")
            return

        mode_id = self.mode.currentData()
        benchmark_map = {
            a.name: (self.results.get(a.name) or self.cache.latest_for_model("ollama", a.name))
            for a in self.assessments
        }

        profile = self._ollama_profile()
        if profile is None:
            QMessageBox.warning(self, "Modo", "Perfil Ollama não encontrado.")
            return

        chosen = {}
        for task in ("chat", "code", "analysis", "ui", "fix", "light"):
            best = choose_model(self.assessments, benchmark_map, mode_id, task)
            if best is not None:
                self.rm.set(TaskRoute(
                    task=task,
                    profile_id=profile.id,
                    model=best.name,
                ))
                chosen[task] = best.name

        self.output.appendPlainText(
            "\n\n=== ROTEAMENTO APLICADO ===\n"
            + "\n".join(f"{k}: {v}" for k, v in chosen.items())
        )

        QMessageBox.information(
            self,
            "Modo aplicado",
            f"Modo {self.mode.currentText().split(' — ')[0]} aplicado ao roteamento."
        )

    def export_report(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar relatório Hardware + IA",
            "fabrica-hardware-ia.json",
            "JSON (*.json)"
        )
        if not filename:
            return

        report = SystemDiagnostics().collect()
        all_results = self.cache.load_all()
        routes = self.rm.list_routes()

        regressions = []
        models = sorted({x.model for x in all_results if x.provider == "ollama"})
        for model in models:
            history = self.cache.history_for_model("ollama", model)
            regressions.append(detect_regression(history))

        out = HardwareAIReportExporter().export_json(
            Path(filename),
            report,
            all_results,
            routes,
            regressions,
        )
        QMessageBox.information(self, "Relatório", f"Relatório salvo em:\n{out}")

    def closeEvent(self, event):
        if self.worker is not None:
            answer = QMessageBox.question(
                self,
                "Benchmark em execução",
                "Há um benchmark em execução. Cancelar e fechar?"
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.worker.request_cancel()
            event.ignore()
            QMessageBox.information(self, "Cancelamento solicitado", "Aguarde o benchmark terminar antes de fechar esta janela.")
            return
        event.accept()
